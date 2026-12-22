"""AT-P001: offline, deny-only delegated-account contract for generated fixtures.

No broker SDK, credentials, networking, order routing, persistence, or live
authority. The caller's anchors and evidence are fixture assertions, not
authentication. Never use this evaluator as an order authorization gate.
"""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re


SCHEMA = "delegated_account_fixture_v1"
MAX_LEASE_MS = 86_400_000   # fixture bound, not a production authorization TTL
MAX_VALUE = 10**15
MAX_AGE_MS = 10_000         # upper bound on a fixture's explicit age limit
PHASES = ("active", "paused", "halted", "revoked")


class MandateError(ValueError):
    """Stable diagnostic; no input text or account identifiers."""


@dataclass(frozen=True, slots=True)
class AccountBinding:
    platform: str
    broker_ref: str
    server_ref: str
    account_ref: str
    host_ref: str
    account_mode: str
    currency: str
    position_mode: str
    connector_sha256: str


@dataclass(frozen=True, slots=True)
class Mandate:
    schema: str
    synthetic_only: bool
    mandate_ref: str
    owner_ref: str
    revision: int
    account: AccountBinding
    scope: str
    issued_ms: int
    expires_ms: int
    max_age_ms: int
    directions: tuple[str, ...]
    strategy_sha256: str
    risk_policy_sha256: str
    max_order_units: int
    max_notional_minor: int
    max_stressed_loss_minor: int


@dataclass(frozen=True, slots=True)
class AuthorityState:
    mandate_sha256: str
    epoch_ref: str
    generation: int
    phase: str


@dataclass(frozen=True, slots=True)
class Intent:
    action: str
    actor: str
    symbol: str
    side: str
    units: int
    notional_minor: int
    stressed_loss_minor: int
    strategy_sha256: str
    risk_policy_sha256: str


@dataclass(frozen=True, slots=True)
class Evidence:
    account: AccountBinding
    mandate_sha256: str
    state_sha256: str
    intent_sha256: str
    observed_ms: int
    quote_ms: int
    account_ms: int
    supervisor_ms: int
    risk_ms: int
    # Assertions only: production proof and custody remain separate gates.
    owner_consent_confirmed: bool
    connected: bool
    terminal_trade_allowed: bool
    program_trade_allowed: bool
    account_trade_allowed: bool
    expert_trade_allowed: bool
    symbol_trade_allowed: bool
    reconciled: bool
    exposure_known: bool
    owned_only: bool
    independent_supervisor_ok: bool
    independent_risk_ok: bool
    no_unresolved_requests: bool
    open_positions: int
    pending_orders: int


@dataclass(frozen=True, slots=True)
class Decision:
    status: str
    reason: str

    @property
    def trading_authorized(self):
        return False

    @property
    def broker_access_authorized(self):
        return False

    @property
    def credential_access_authorized(self):
        return False

    @property
    def recovery_authorized(self):
        return False

    @property
    def mandate_activated(self):
        return False


def _choice(value, choices, error):
    if type(value) is not str or value not in choices:
        raise MandateError(error)


def _ref(value):
    if type(value) is not str or not re.fullmatch(r"fixture-[a-z0-9_-]{1,60}", value):
        raise MandateError("fixture_identity_required")


def _hash(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise MandateError("invalid_digest")


def _int(value, lo=0, hi=MAX_VALUE):
    if type(value) is not int or not lo <= value <= hi:
        raise MandateError("invalid_integer")


def _boolean(value):
    if type(value) is not bool:
        raise MandateError("invalid_boolean")


def _account(value):
    if type(value) is not AccountBinding:
        raise MandateError("invalid_account_binding")
    _choice(value.platform, ("mt5", "mt4"), "unsupported_platform")
    for ref in (value.broker_ref, value.server_ref, value.account_ref, value.host_ref):
        _ref(ref)
    _choice(value.account_mode, ("demo",), "non_demo_fixture")
    _choice(value.currency, ("USD",), "unsupported_fixture_currency")
    _choice(value.position_mode, ("netting", "hedging") if value.platform == "mt5" else ("ticket",),
            "unsupported_position_mode")
    _hash(value.connector_sha256)


def _mandate(value):
    if type(value) is not Mandate:
        raise MandateError("invalid_mandate")
    _choice(value.schema, (SCHEMA,), "invalid_schema")
    if value.synthetic_only is not True:
        raise MandateError("synthetic_only")
    _ref(value.mandate_ref)
    _ref(value.owner_ref)
    _int(value.revision, 1)
    _account(value.account)
    _choice(value.scope, ("observe", "synthetic_demo"), "scope_not_supported")
    _int(value.issued_ms, 1)
    _int(value.expires_ms, 1)
    if not 0 < value.expires_ms - value.issued_ms <= MAX_LEASE_MS:
        raise MandateError("invalid_fixture_lease")
    _int(value.max_age_ms, 1, MAX_AGE_MS)
    _hash(value.strategy_sha256)
    _hash(value.risk_policy_sha256)
    if (type(value.directions) is not tuple or len(value.directions) > 2
            or any(type(side) is not str for side in value.directions)
            or value.directions not in ((), ("buy",), ("sell",), ("buy", "sell"))):
        raise MandateError("invalid_direction_scope")
    caps = (value.max_order_units, value.max_notional_minor, value.max_stressed_loss_minor)
    for cap in caps:
        _int(cap)
    if value.scope == "observe":
        if any(caps) or value.directions:
            raise MandateError("observe_has_trade_scope")
    elif not value.directions or not all(caps):
        raise MandateError("explicit_positive_fixture_caps_required")


def _state(value):
    if type(value) is not AuthorityState:
        raise MandateError("invalid_authority_state")
    _hash(value.mandate_sha256)
    _ref(value.epoch_ref)
    _int(value.generation)
    _choice(value.phase, PHASES, "invalid_authority_phase")


def _intent(value):
    if type(value) is not Intent:
        raise MandateError("invalid_intent")
    _choice(value.action, ("observe", "increase", "recovery_review"), "unsupported_action")
    _choice(value.actor, ("owner_view", "deterministic_strategy", "owner_recovery"), "untrusted_actor")
    for amount in (value.units, value.notional_minor, value.stressed_loss_minor):
        _int(amount)
    if value.action == "increase":
        _choice(value.actor, ("deterministic_strategy",), "untrusted_actor")
        _choice(value.symbol, ("EURUSD",), "symbol_out_of_scope")
        _choice(value.side, ("buy", "sell"), "direction_out_of_scope")
        if not all((value.units, value.notional_minor, value.stressed_loss_minor)):
            raise MandateError("explicit_positive_fixture_estimate_required")
        _hash(value.strategy_sha256)
        _hash(value.risk_policy_sha256)
    else:
        _choice(value.actor, ("owner_view",) if value.action == "observe" else ("owner_recovery",),
                "untrusted_actor")
        for field in (value.symbol, value.side, value.strategy_sha256, value.risk_policy_sha256):
            _choice(field, ("",), "unexpected_trade_fields")
        if any((value.units, value.notional_minor, value.stressed_loss_minor)):
            raise MandateError("unexpected_trade_fields")


def _evidence(value):
    if type(value) is not Evidence:
        raise MandateError("invalid_evidence")
    _account(value.account)
    for digest in (value.mandate_sha256, value.state_sha256, value.intent_sha256):
        _hash(digest)
    for stamp in (value.observed_ms, value.quote_ms, value.account_ms, value.supervisor_ms, value.risk_ms):
        _int(stamp, 1)
    for flag in (value.owner_consent_confirmed, value.connected, value.terminal_trade_allowed,
                 value.program_trade_allowed, value.account_trade_allowed, value.expert_trade_allowed,
                 value.symbol_trade_allowed, value.reconciled, value.exposure_known, value.owned_only,
                 value.independent_supervisor_ok, value.independent_risk_ok, value.no_unresolved_requests):
        _boolean(flag)
    _int(value.open_positions)
    _int(value.pending_orders)


def identity(value):
    """Domain-separated canonical hash, after exact fixture validation."""
    if type(value) is Mandate:
        kind, validate = "mandate", _mandate
    elif type(value) is AuthorityState:
        kind, validate = "state", _state
    elif type(value) is Intent:
        kind, validate = "intent", _intent
    elif type(value) is Evidence:
        kind, validate = "evidence", _evidence
    else:
        raise MandateError("unsupported_identity")
    validate(value)
    body = json.dumps(asdict(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return sha256((SCHEMA + "\0" + kind + "\0" + body).encode("ascii")).hexdigest()


def restart_halted(mandate, *, epoch_ref):
    """No activation method exists. A new process starts halted."""
    _mandate(mandate)
    digest = identity(mandate)
    _ref(epoch_ref)
    return AuthorityState(digest, epoch_ref, 0, "halted")


def restrict_state(state, *, event, new_epoch_ref=None):
    """Pure monotone reducer; not a durable/authenticated revocation store."""
    _state(state)
    _choice(event, ("pause", "halt", "revoke", "restart"), "unknown_restriction")
    if event == "restart":
        _ref(new_epoch_ref)
        if new_epoch_ref == state.epoch_ref:
            raise MandateError("restart_requires_new_epoch")
    elif new_epoch_ref is not None:
        raise MandateError("unexpected_epoch")
    if state.phase == "revoked":
        return state
    target = {"pause": "paused", "halt": "halted", "revoke": "revoked", "restart": "halted"}[event]
    phase = PHASES[max(PHASES.index(state.phase), PHASES.index(target))]
    epoch = new_epoch_ref if event == "restart" else state.epoch_ref
    if phase == state.phase and epoch == state.epoch_ref:
        return state
    _int(state.generation + 1)
    return replace(state, generation=state.generation + 1, phase=phase, epoch_ref=epoch)


def _fresh(stamp, now, max_age):
    return 0 <= now - stamp <= max_age


def assess_fixture(*, mandate, state, intent, evidence, expected_mandate_sha256,
                   expected_state_sha256, expected_evidence_sha256, now_ms):
    """Evaluate generated evidence only; never grants any external authority."""
    try:
        if tuple(type(value) for value in (mandate, state, intent, evidence)) != (Mandate, AuthorityState, Intent, Evidence):
            raise MandateError("invalid_fixture_input_types")
        _int(now_ms, 1)
        for digest in (expected_mandate_sha256, expected_state_sha256, expected_evidence_sha256):
            _hash(digest)
        m, s, i, e = (identity(item) for item in (mandate, state, intent, evidence))
        if m != expected_mandate_sha256 or s != expected_state_sha256 or e != expected_evidence_sha256:
            raise MandateError("external_checkpoint_mismatch")
        if state.mandate_sha256 != m or evidence.mandate_sha256 != m or evidence.state_sha256 != s:
            raise MandateError("authority_binding_mismatch")
        if evidence.intent_sha256 != i:
            raise MandateError("intent_binding_mismatch")
        if evidence.account != mandate.account:
            raise MandateError("account_binding_mismatch")
        # Recovery has a separate ownership/reconciliation protocol (P002/P004).
        # Neither revoked consent, paused state nor an apparent emergency
        # creates automatic authority to cancel, modify or flatten positions.
        if intent.action == "recovery_review":
            return Decision("blocked", "separate_recovery_mandate_required")
        if state.phase != "active":
            raise MandateError("authority_not_active")
        if not mandate.issued_ms <= now_ms < mandate.expires_ms:
            raise MandateError("fixture_lease_not_current")
        if not evidence.owner_consent_confirmed:
            raise MandateError("owner_consent_unverified")
        if not evidence.connected:
            raise MandateError("terminal_unavailable")
        if not all(_fresh(stamp, now_ms, mandate.max_age_ms)
                   and stamp >= mandate.issued_ms for stamp in (evidence.observed_ms, evidence.account_ms)):
            raise MandateError("account_evidence_stale_future_or_prelease")
        if evidence.account_ms > evidence.observed_ms:
            raise MandateError("evidence_chronology_invalid")
        if intent.action == "observe":
            return Decision("fixture_contract_met", "observation_fixture_only")
        if mandate.scope != "synthetic_demo":
            raise MandateError("scope_denies_increase")
        if intent.side not in mandate.directions:
            raise MandateError("direction_out_of_scope")
        if intent.strategy_sha256 != mandate.strategy_sha256 or intent.risk_policy_sha256 != mandate.risk_policy_sha256:
            raise MandateError("frozen_strategy_or_risk_mismatch")
        if not all((evidence.terminal_trade_allowed, evidence.program_trade_allowed,
                    evidence.account_trade_allowed, evidence.expert_trade_allowed,
                    evidence.symbol_trade_allowed)):
            raise MandateError("platform_permission_denied")
        if not all(_fresh(stamp, now_ms, mandate.max_age_ms) and stamp >= mandate.issued_ms
                   for stamp in (evidence.quote_ms, evidence.supervisor_ms, evidence.risk_ms)):
            raise MandateError("entry_evidence_stale_future_or_prelease")
        if not max(evidence.account_ms, evidence.quote_ms, evidence.supervisor_ms) <= evidence.risk_ms <= evidence.observed_ms:
            raise MandateError("evidence_chronology_invalid")
        if not evidence.independent_supervisor_ok or not evidence.independent_risk_ok:
            raise MandateError("independent_gate_denied")
        if not all((evidence.reconciled, evidence.exposure_known, evidence.owned_only,
                    evidence.no_unresolved_requests)):
            raise MandateError("reconciliation_unverified")
        # The initial contract is deliberately dedicated, flat, EURUSD/USD.
        # Existing exposure cannot be managed or netted through this evaluator.
        if evidence.open_positions or evidence.pending_orders:
            raise MandateError("dedicated_flat_account_required")
        if (intent.units > mandate.max_order_units or
                intent.notional_minor > mandate.max_notional_minor or
                intent.stressed_loss_minor > mandate.max_stressed_loss_minor):
            raise MandateError("fixture_mandate_cap_exceeded")
        return Decision("fixture_contract_met", "entry_fixture_only")
    except MandateError as exc:
        return Decision("blocked", str(exc))
