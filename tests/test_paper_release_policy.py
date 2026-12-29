import copy
from dataclasses import asdict, replace
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import unittest

from autotrader.paper_release_policy import PROTOCOL, identity, review, signing_bytes
from autotrader.risk_receipt import _encode
from autotrader.risk_gate import Policy, Snapshot
from autotrader.supervisor_health import Clock
from autotrader.supervisor_channel import ProbeResult
from autotrader.supervisor_recovery import RecoveryAssessment
from autotrader.pullback_loss_journal import LossSnapshot, Checkpoint
from autotrader.tick_execution import EntryObservation
from autotrader.signed_trial_review import OPENSSL

BOOT = "12345678-1234-1234-1234-123456789abc"

class PaperReleasePolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.keys = {}
        cls.trust = {"protocol": PROTOCOL, "keys": {}, "revoked": []}
        for role in ("proposer", "reviewer"):
            private = cls.root / (role + ".pem")
            public = cls.root / (role + ".der")
            subprocess.run([OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(private)],
                           check=True, capture_output=True, timeout=5)
            subprocess.run([OPENSSL, "pkey", "-in", str(private), "-pubout", "-outform", "DER",
                            "-out", str(public)], check=True, capture_output=True, timeout=5)
            cls.keys[role] = private
            cls.trust["keys"][role] = {"principal": "test-" + role,
                                      "public_der_hex": public.read_bytes().hex()}

    def signed(self, plan):
        message = self.root / "message"
        message.write_bytes(signing_bytes(plan))
        signatures = {}
        for role, key in self.keys.items():
            sig = self.root / (role + ".sig")
            subprocess.run([OPENSSL, "pkeyutl", "-sign", "-inkey", str(key),
                            "-rawin", "-in", str(message), "-out", str(sig)],
                           check=True, capture_output=True, timeout=5)
            signatures[role] = sig.read_bytes().hex()
        return {"plan": plan, "signatures": signatures}

    def setUp(self):
        self.policy = Policy()
        self.loss = LossSnapshot(Checkpoint(0, "a"*64), "fixture-journal", "b"*64,
                                 "two_loss_latch", 0, False, False, None, 0, 0)
        self.snapshot = Snapshot(D(1000), D(1000), D(1000), D(1000), D("1.05"),
                         D("1.0501"), D(100), D(100), D(10000), D(".05"),
                         D(".001"), D(".0001"), 10000, 9900, 9900, True, True, True, True)
        self.plan = {"protocol": PROTOCOL, "mode": "synthetic_paper_only",
                     "case_id": "fixture-case", "runtime_sha256": "c"*64,
                     "candidate_sha256": "d"*64, "tape_sha256": "e"*64,
                     "implementation_sha256": "f"*64,
                     "policy_sha256": identity(asdict(self.policy)),
                     "loss_sha256": identity(asdict(self.loss)),
                     "trust_sha256": identity(self.trust), "boot": BOOT,
                     "issued_ms": 9000, "expires_ms": 15000}
        self.env = self.signed(self.plan)
        self.args = dict(expected_plan_sha256=identity(self.plan),
                         trust=_encode(self.trust), expected_trust_sha256=identity(self.trust),
                         now=Clock(BOOT, 10100, 10100), observed=Clock(BOOT, 10000, 10000),
                         case_id=self.plan["case_id"],
                         **{k:self.plan[k] for k in ("runtime_sha256", "candidate_sha256",
                                                     "tape_sha256", "implementation_sha256")},
                         probe=ProbeResult(True, True, "persistent_halt"),
                         recovery=RecoveryAssessment("synthetic_gross_flat_consistent_halted", False),
                         snapshot=self.snapshot, policy=self.policy, loss=self.loss,
                         news=EntryObservation("clear", "verified", ("1"*64, "2"*64)),
                         persistent_halt=True, prior_attempt=False)

    def check(self, *, eligible=False, envelope=None, **kw):
        result = review(_encode(self.env) if envelope is None else envelope, **(self.args | kw))
        self.assertEqual(result.status, "fixture_review_eligible_halted" if eligible else "blocked", result)
        self.assertFalse(result.paper_authorized)
        self.assertFalse(result.trading_authorized)
        self.assertFalse(result.retry_authorized)
        self.assertTrue(self.snapshot.halted)

    def test_positive_fixture_remains_halted(self):
        self.check(eligible=True)

    def test_wrong_scope_and_external_pins(self):
        for k, v in (("runtime_sha256", "0"*64), ("candidate_sha256", "0"*64),
                     ("tape_sha256", "0"*64), ("implementation_sha256", "0"*64),
                     ("case_id", "fixture-other"), ("expected_plan_sha256", "0"*64),
                     ("expected_trust_sha256", "0"*64)):
            with self.subTest(k=k):
                self.check(**{k:v})

    def test_missing_halt_prior_attempt_and_invalid_flags(self):
        for kw in (dict(persistent_halt=False), dict(prior_attempt=True),
                   dict(persistent_halt=1), dict(prior_attempt=0)):
            self.check(**kw)

    def test_clock_and_expiration(self):
        for now in (Clock(BOOT, 9000, 9000), Clock(BOOT, 13000, 13000),
                    Clock(BOOT, 10000, 12000), Clock(BOOT, 15000, 15000),
                    Clock("abcdefab-abcd-abcd-abcd-abcdefabcdef", 10100, 10100)):
            self.check(now=now)

    def test_supervisor_and_reconciliation_failures(self):
        self.check(probe=ProbeResult(False, False, "unavailable"))
        self.check(probe=ProbeResult(True, False, "unhealthy"))
        self.check(recovery=RecoveryAssessment("exposure_unresolved", True))
        self.check(recovery=RecoveryAssessment("synthetic_gross_flat_consistent_halted", True))

    def test_news_and_risk_veto(self):
        self.check(news=EntryObservation("unverified", "unknown"))
        self.check(news=EntryObservation("clear", "verified", ("1"*64, "1"*64)))
        self.check(news=EntryObservation("blocked", "news", ("1"*64, "2"*64), ("event",)))
        for kw in (dict(ask=D("1.051")), dict(quote_ms=0), dict(flat=False),
                   dict(halted=False), dict(demo=False), dict(reconciled=False)):
            self.check(snapshot=replace(self.snapshot, **kw))
        self.check(policy=Policy(max_units=D(100)))

    def test_loss_journal_veto(self):
        for kw in (dict(loss_latched=True), dict(restart_hold=True), dict(active_case_id="other"),
                   dict(consecutive_losses=2), dict(mode="count_only"), dict(closed_count=1)):
            self.check(loss=replace(self.loss, **kw))

    def test_signed_but_unsafe_policy_and_loss_still_denied(self):
        loss = replace(self.loss, consecutive_losses=2, loss_latched=False)
        plan = self.plan | {"loss_sha256": identity(asdict(loss))}
        self.check(envelope=_encode(self.signed(plan)), expected_plan_sha256=identity(plan),
                   loss=loss)
        policy = Policy(max_units=D(20000))
        plan = self.plan | {"policy_sha256": identity(asdict(policy))}
        self.check(envelope=_encode(self.signed(plan)), expected_plan_sha256=identity(plan),
                   policy=policy)

    def test_forged_and_missing_signature(self):
        forged = copy.deepcopy(self.env)
        forged["signatures"]["reviewer"] = "0"*128
        self.check(envelope=_encode(forged))
        del forged["signatures"]["reviewer"]
        self.check(envelope=_encode(forged))

    def test_wrong_mode_even_with_real_test_signatures(self):
        changed = self.plan | {"mode": "live"}
        self.check(envelope=_encode(self.signed(changed)), expected_plan_sha256=identity(changed))

    def test_duplicate_test_identity_and_revocation(self):
        for change in ("duplicate_key", "duplicate_principal", "revoked"):
            trust = copy.deepcopy(self.trust)
            if change == "duplicate_key":
                trust["keys"]["reviewer"]["public_der_hex"] = trust["keys"]["proposer"]["public_der_hex"]
            elif change == "duplicate_principal":
                trust["keys"]["reviewer"]["principal"] = trust["keys"]["proposer"]["principal"]
            else:
                trust["revoked"] = ["reviewer"]
            plan = self.plan | {"trust_sha256": identity(trust)}
            self.check(envelope=_encode(self.signed(plan)), expected_plan_sha256=identity(plan),
                       trust=_encode(trust), expected_trust_sha256=identity(trust))

    def test_noncanonical_and_oversized(self):
        self.check(envelope=_encode(self.env) + b"\n")
        self.check(envelope=b"x"*16385)
