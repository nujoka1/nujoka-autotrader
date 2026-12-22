from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import unittest

from autotrader.delegated_mandate import (
    SCHEMA, AccountBinding, Mandate, AuthorityState, Intent, Evidence,
    MandateError, identity, restart_halted, restrict_state, assess_fixture,
)


def digest(value):
    return sha256(value.encode()).hexdigest()


NOW = 1_000_000
BINDING = AccountBinding("mt5", "fixture-broker", "fixture-server",
                         "fixture-a", "fixture-host", "demo", "USD",
                         "hedging", digest("connector"))


class DelegatedMandateTests(unittest.TestCase):
    def build(self, *, account=BINDING, scope="synthetic_demo", phase="active"):
        # All quantities and identities are invented fixture values.
        observing = scope == "observe"
        mandate = Mandate(
            SCHEMA, True, "fixture-mandate", "fixture-owner", 1, account,
            scope, NOW-1000, NOW+1000, 100, () if observing else ("buy",),
            digest("strategy"), digest("risk"), 0 if observing else 42,
            0 if observing else 314, 0 if observing else 17,
        )
        state = AuthorityState(identity(mandate), "fixture-epoch", 7, phase)
        intent = (Intent("observe", "owner_view", "", "", 0, 0, 0, "", "")
                  if observing else Intent("increase", "deterministic_strategy", "EURUSD", "buy",
                                           40, 300, 16, mandate.strategy_sha256, mandate.risk_policy_sha256))
        evidence = Evidence(
            account, identity(mandate), identity(state), identity(intent),
            NOW, NOW-4, NOW-3, NOW-2, NOW-1,
            True, True, True, True, True, True, True, True, True, True, True, True, True, 0, 0,
        )
        return self.bind(mandate, state, intent, evidence)

    def bind(self, mandate, state, intent, evidence, **overrides):
        return dict(mandate=mandate, state=state, intent=intent, evidence=evidence,
                    expected_mandate_sha256=identity(mandate),
                    expected_state_sha256=identity(state),
                    expected_evidence_sha256=identity(evidence), now_ms=NOW) | overrides

    def rebound(self, packet, **changes):
        """Rebind the mock evidence; no actual evidence authentication."""
        mandate = changes.get("mandate", packet["mandate"])
        state = changes.get("state", packet["state"])
        intent = changes.get("intent", packet["intent"])
        evidence = changes.get("evidence", packet["evidence"])
        state = replace(state, mandate_sha256=identity(mandate))
        evidence = replace(evidence, mandate_sha256=identity(mandate),
                           state_sha256=identity(state), intent_sha256=identity(intent))
        return self.bind(mandate, state, intent, evidence)

    def check(self, packet, status, reason):
        decision = assess_fixture(**packet)
        self.assertEqual((decision.status, decision.reason), (status, reason))
        for flag in ("trading_authorized", "broker_access_authorized", "credential_access_authorized",
                     "recovery_authorized", "mandate_activated"):
            self.assertIs(getattr(decision, flag), False)
        return decision

    def blocked(self, packet, reason):
        return self.check(packet, "blocked", reason)

    def test_positive_fixture_never_authorizes_any_external_action(self):
        packet = self.build()
        decision = self.check(packet, "fixture_contract_met", "entry_fixture_only")
        with self.assertRaises(FrozenInstanceError):
            decision.status = "authorized"

    def test_platform_position_modes_separate_and_positive_fixture_only(self):
        for account in (replace(BINDING, position_mode="netting"),
                        replace(BINDING, platform="mt4", position_mode="ticket")):
            self.check(self.build(account=account), "fixture_contract_met", "entry_fixture_only")
        p = self.build()
        for account in (replace(BINDING, platform="mt4"),
                        replace(BINDING, position_mode="ticket"),
                        replace(BINDING, position_mode="exchange"),
                        replace(BINDING, platform="ctrader")):
            with self.subTest(account=account):
                result = assess_fixture(**(p | {"mandate": replace(p["mandate"], account=account)}))
                self.assertEqual(result.status, "blocked")

    def test_real_contest_unknown_modes_and_raw_identity_rejected(self):
        p = self.build()
        for mode in ("real", "contest", "unknown", "DEMO", None):
            self.blocked(p | {"mandate": replace(p["mandate"],
                         account=replace(BINDING, account_mode=mode))}, "non_demo_fixture")
        for ref in ("123456", "actual-account", "", "fixture-../account"):
            self.blocked(p | {"mandate": replace(p["mandate"],
                         account=replace(BINDING, account_ref=ref))}, "fixture_identity_required")
        self.blocked(p | {"mandate": replace(p["mandate"], synthetic_only=False)}, "synthetic_only")

    def test_full_account_binding_not_just_account_number(self):
        p = self.build()
        cases = dict(broker_ref="fixture-other", server_ref="fixture-other", account_ref="fixture-other",
                     host_ref="fixture-other", connector_sha256=digest("wrong"), position_mode="netting")
        for field, value in cases.items():
            with self.subTest(field=field):
                e = replace(p["evidence"], account=replace(BINDING, **{field: value}))
                self.blocked(self.rebound(p, evidence=e), "account_binding_mismatch")
        other = replace(BINDING, platform="mt4", position_mode="ticket")
        self.blocked(self.rebound(p, evidence=replace(p["evidence"], account=other)), "account_binding_mismatch")

    def test_unqualified_currency_rejected(self):
        p = self.build()
        self.blocked(p | {"mandate": replace(p["mandate"], account=replace(BINDING, currency="EUR"))},
                     "unsupported_fixture_currency")

    def test_external_checkpoints_no_self_authorization(self):
        p = self.build()
        for field in ("expected_mandate_sha256", "expected_state_sha256", "expected_evidence_sha256"):
            self.blocked(p | {field: digest("other")}, "external_checkpoint_mismatch")
        # A modified cap is not silently accepted even when other inputs stay fixed.
        self.blocked(p | {"mandate": replace(p["mandate"], max_order_units=43)}, "external_checkpoint_mismatch")

    def test_wrong_authority_or_replayed_intent_receipt_rejected(self):
        p = self.build()
        e = replace(p["evidence"], mandate_sha256=digest("other"))
        self.blocked(self.bind(p["mandate"], p["state"], p["intent"], e), "authority_binding_mismatch")
        e = replace(p["evidence"], state_sha256=digest("other"))
        self.blocked(self.bind(p["mandate"], p["state"], p["intent"], e), "authority_binding_mismatch")
        self.blocked(p | {"intent": replace(p["intent"], units=41)}, "intent_binding_mismatch")

    def test_pause_halt_revoke_monotone_idempotent_no_resume(self):
        p = self.build()
        state = p["state"]
        for event, phase in (("pause", "paused"), ("halt", "halted"), ("revoke", "revoked")):
            newer = restrict_state(state, event=event)
            self.assertEqual(newer.phase, phase)
            self.assertEqual(newer.generation, state.generation+1)
            self.assertEqual(restrict_state(newer, event=event), newer)
            self.blocked(self.rebound(p, state=newer), "authority_not_active")
            state = newer
        self.assertEqual(restrict_state(state, event="pause"), state)
        self.assertEqual(restrict_state(state, event="restart", new_epoch_ref="fixture-reboot"), state)
        with self.assertRaises(MandateError):
            restrict_state(state, event="resume")

    def test_restart_halted_epoch_and_stale_checkpoint(self):
        p = self.build()
        cold = restart_halted(p["mandate"], epoch_ref="fixture-new")
        self.assertEqual(cold.phase, "halted")
        self.blocked(self.rebound(p, state=cold), "authority_not_active")
        new = restrict_state(p["state"], event="restart", new_epoch_ref="fixture-new")
        self.assertNotEqual(identity(new), identity(p["state"]))
        self.blocked(self.rebound(p, state=new), "authority_not_active")
        self.blocked(p | {"expected_state_sha256": identity(new)}, "external_checkpoint_mismatch")
        with self.assertRaises(MandateError):
            restrict_state(p["state"], event="restart", new_epoch_ref=p["state"].epoch_ref)

    def test_pause_and_revocation_do_not_imply_flatten_authority(self):
        p = self.build()
        action = Intent("recovery_review", "owner_recovery", "", "", 0, 0, 0, "", "")
        for state in (p["state"], restrict_state(p["state"], event="pause"),
                      restrict_state(p["state"], event="revoke")):
            self.blocked(self.rebound(p, state=state, intent=action), "separate_recovery_mandate_required")
        for action in ("flatten", "cancel", "close", "modify_stop", "withdraw"):
            self.blocked(p | {"intent": replace(p["intent"], action=action)}, "unsupported_action")

    def test_expiry_boundary_and_owner_consent(self):
        p = self.build()
        for now in (p["mandate"].issued_ms-1, p["mandate"].expires_ms, p["mandate"].expires_ms+1):
            self.blocked(p | {"now_ms": now}, "fixture_lease_not_current")
        e = replace(p["evidence"], owner_consent_confirmed=False)
        self.blocked(self.rebound(p, evidence=e), "owner_consent_unverified")

    def test_lease_revision_limits_and_invalid_tuple(self):
        p = self.build()
        m = p["mandate"]
        for changes, reason in (
            ({"revision": 0}, "invalid_integer"),
            ({"expires_ms": m.issued_ms}, "invalid_fixture_lease"),
            ({"expires_ms": m.issued_ms+86_400_001}, "invalid_fixture_lease"),
            ({"max_age_ms": 0}, "invalid_integer"),
            ({"directions": ("buy", "buy")}, "invalid_direction_scope"),
            ({"directions": ["buy"]}, "invalid_direction_scope"),
            ({"directions": ("buy", 1)}, "invalid_direction_scope"),
            ({"max_order_units": 0}, "explicit_positive_fixture_caps_required"),
        ):
            self.blocked(p | {"mandate": replace(m, **changes)}, reason)

    def test_observe_has_no_increase_scope_and_no_disabled_permission_bypass(self):
        p = self.build(scope="observe")
        e = replace(p["evidence"], terminal_trade_allowed=False, program_trade_allowed=False,
                    account_trade_allowed=False, expert_trade_allowed=False, symbol_trade_allowed=False)
        self.check(self.rebound(p, evidence=e), "fixture_contract_met", "observation_fixture_only")
        i = self.build()["intent"]
        self.blocked(self.rebound(p, intent=i), "scope_denies_increase")
        self.blocked(p | {"mandate": replace(p["mandate"], max_order_units=1)}, "observe_has_trade_scope")
        self.blocked(self.rebound(p, state=restrict_state(p["state"], event="revoke")), "authority_not_active")

    def test_each_platform_permission_and_connection_individually_required(self):
        p = self.build()
        for field in ("terminal_trade_allowed", "program_trade_allowed", "account_trade_allowed",
                      "expert_trade_allowed", "symbol_trade_allowed"):
            self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: False})),
                         "platform_permission_denied")
        self.blocked(self.rebound(p, evidence=replace(p["evidence"], connected=False)), "terminal_unavailable")

    def test_account_and_observation_freshness_strict(self):
        p = self.build()
        for field in ("observed_ms", "account_ms"):
            for stamp in (NOW-101, NOW+1, p["mandate"].issued_ms-1):
                self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: stamp})),
                             "account_evidence_stale_future_or_prelease")
        self.blocked(self.rebound(p, evidence=replace(p["evidence"], observed_ms=NOW-10)),
                     "evidence_chronology_invalid")

    def test_quote_supervisor_and_risk_freshness_separate(self):
        p = self.build()
        for field in ("quote_ms", "supervisor_ms", "risk_ms"):
            for stamp in (NOW-101, NOW+1, p["mandate"].issued_ms-1):
                self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: stamp})),
                             "entry_evidence_stale_future_or_prelease")
        self.blocked(self.rebound(p, evidence=replace(p["evidence"], risk_ms=NOW-10)),
                     "evidence_chronology_invalid")

    def test_reconciliation_and_independent_gate_no_bypass(self):
        p = self.build()
        for field in ("independent_supervisor_ok", "independent_risk_ok"):
            self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: False})),
                         "independent_gate_denied")
        for field in ("reconciled", "exposure_known", "owned_only", "no_unresolved_requests"):
            self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: False})),
                         "reconciliation_unverified")
        for field in ("open_positions", "pending_orders"):
            self.blocked(self.rebound(p, evidence=replace(p["evidence"], **{field: 1})),
                         "dedicated_flat_account_required")

    def test_mandate_caps_in_exact_units_and_cents(self):
        p = self.build()
        for field, amount in (("units", 43), ("notional_minor", 315), ("stressed_loss_minor", 18)):
            self.blocked(self.rebound(p, intent=replace(p["intent"], **{field: amount})),
                         "fixture_mandate_cap_exceeded")
        limit = replace(p["intent"], units=42, notional_minor=314, stressed_loss_minor=17)
        self.check(self.rebound(p, intent=limit), "fixture_contract_met", "entry_fixture_only")
        for amount in (True, 1.0, -1, 10**16):
            self.blocked(p | {"intent": replace(p["intent"], units=amount)}, "invalid_integer")

    def test_no_llm_actor_strategy_or_risk_mutation_symbol_or_side_expansion(self):
        p = self.build()
        for actor in ("llm", "operator", "owner_view", "owner_recovery"):
            self.blocked(p | {"intent": replace(p["intent"], actor=actor)}, "untrusted_actor")
        for field in ("strategy_sha256", "risk_policy_sha256"):
            self.blocked(self.rebound(p, intent=replace(p["intent"], **{field: digest("new")})),
                         "frozen_strategy_or_risk_mismatch")
        self.blocked(p | {"intent": replace(p["intent"], symbol="XAUUSD")}, "symbol_out_of_scope")
        self.blocked(self.rebound(p, intent=replace(p["intent"], side="sell")), "direction_out_of_scope")

    def test_strict_input_roles_booleans_and_malformed_digests(self):
        p = self.build()
        for key in ("mandate", "state", "intent", "evidence"):
            self.blocked(p | {key: {}}, "invalid_fixture_input_types")
        self.blocked(p | {"mandate": p["evidence"]}, "invalid_fixture_input_types")
        self.blocked(p | {"evidence": replace(p["evidence"], independent_risk_ok=1)}, "invalid_boolean")
        self.blocked(p | {"expected_evidence_sha256": "wrong"}, "invalid_digest")
        self.blocked(p | {"now_ms": False}, "invalid_integer")
        with self.assertRaises(MandateError):
            restart_halted(p["intent"], epoch_ref="fixture-new")

    def test_canonical_hash_domains_and_all_bindings_immutable(self):
        p = self.build()
        self.assertEqual(identity(p["mandate"]), identity(replace(p["mandate"])))
        self.assertEqual(len({identity(p[key]) for key in ("mandate", "state", "intent", "evidence")}), 4)
        for field in ("owner_ref", "mandate_ref"):
            self.assertNotEqual(identity(p["mandate"]), identity(replace(p["mandate"], **{field: "fixture-other"})))
        for key in ("mandate", "state", "intent", "evidence"):
            value = p[key]
            field = next(iter(value.__dataclass_fields__))
            with self.assertRaises(FrozenInstanceError):
                setattr(value, field, getattr(value, field))
