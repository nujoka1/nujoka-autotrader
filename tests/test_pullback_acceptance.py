import copy
from dataclasses import FrozenInstanceError
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from autotrader.pullback_acceptance import (
    PROTOCOL, OPENSSL, CHECKS, CONTEXT_CHECKS, SCENARIOS, criteria, identity,
    artifact, freeze_claims, review_claims, signing_bytes, assess_fixture,
)
from autotrader.pullback_research_protocol import PRIMARY

FROZEN="2026-12-22T09:00:00Z"
STARTED="2026-12-22T09:01:00Z"
FINISHED="2026-12-22T09:02:00Z"
REVIEWED="2026-12-22T09:03:00Z"
EXPIRES="2026-12-22T10:00:00Z"
NOW="2026-12-22T09:04:00Z"


def digest(label):
    return sha256(label.encode()).hexdigest()


class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix="at-m010-test-keys-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name)
        cls.private={}
        cls.trust={"schema":PROTOCOL,"synthetic_only":True,"keys":{},"revoked":[]}
        for role in ("proposer","reviewer"):
            private=cls.root/(role+".pem")
            public=cls.root/(role+".der")
            subprocess.run([OPENSSL,"genpkey","-algorithm","ED25519","-out",str(private)],
                            check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            subprocess.run([OPENSSL,"pkey","-in",str(private),"-pubout","-outform","DER",
                            "-out",str(public)],check=True,stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,timeout=5)
            body=public.read_bytes()
            cls.private[role]=private
            cls.trust["keys"][sha256(body).hexdigest()]={"principal":"test-"+role,
                                                       "role":role,"public_der_hex":body.hex()}

    def sign(self,claims):
        # Real Ed25519 signatures under ephemeral test keys only.
        data=self.root/"payload.bin"
        data.write_bytes(signing_bytes(claims))
        signatures={}
        for role in ("proposer","reviewer"):
            signature=self.root/(role+".sig")
            subprocess.run([OPENSSL,"pkeyutl","-sign","-inkey",str(self.private[role]),
                            "-rawin","-in",str(data),"-out",str(signature)],
                           check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            signatures[role]=signature.read_bytes().hex()
        return {"claims":claims,"signatures":signatures}

    def make(self,context=False):
        candidate={"market":PRIMARY.market,"confirmation":PRIMARY.confirmation,
                   "exit_mode":PRIMARY.exit_mode,"loss_mode":"count_only",
                   "context_mode":"majority" if context else "none","policy_sha256":digest("fixture-policy")}
        seal={"schema":PROTOCOL,"synthetic_only":True,"trial_id":"fixture-test",
              "candidate":candidate,"candidate_sha256":identity(candidate),
              **{k+"_sha256":digest(k) for k in ("implementation","registration","data","calendar","cost","benchmark")},
              "criteria_sha256":identity(criteria()),"development_start":"2016-12-01",
              "development_end_exclusive":"2025-01-01","frozen_utc":FROZEN}
        trust=copy.deepcopy(self.trust)
        freeze=self.sign(freeze_claims(seal,trust,issued_utc=FROZEN,expires_utc=EXPIRES))
        freeze_sha=identity(freeze)
        checks=dict(CHECKS)
        if context:
            checks["context"]=CONTEXT_CHECKS
        rows=[]
        for kind,fields in checks.items():
            payload={"checks":{name:True for name in fields}}
            if kind=="statistics":
                payload["scenarios"]=[self.scenario(name,context) for name in SCENARIOS]
            rows.append(artifact(kind,identity(seal),FINISHED,payload))
        packet={"schema":PROTOCOL,"synthetic_only":True,"seal_sha256":identity(seal),
                "freeze_sha256":freeze_sha,"run_started_utc":STARTED,
                "run_finished_utc":FINISHED,"artifacts":rows}
        review=self.sign(review_claims(seal,trust,freeze_sha,identity(packet),
                                      issued_utc=REVIEWED,expires_utc=EXPIRES))
        return {"seal":seal,"trust":trust,"freeze":freeze,"packet":packet,"review":review,
                "expected_freeze_sha256":freeze_sha,"expected_trust_sha256":identity(trust),"now_utc":NOW}

    @staticmethod
    def scenario(name,context):
        return {"name":name,"trades":30,"net_r":"6/1","lower_total_r":"1/1",
                "adjusted_p":"1/20","max_drawdown_r":"5/1","unresolved":0,
                "benchmark_net_r":"2/1","benchmark_delta_r":"4/1",
                "paired_delta_r":"4/1" if context else None,
                "folds":[{"id":i,"start":f"{year}-01-01","end_exclusive":f"{year}-04-01",
                          "trades":10,"net_r":"2/1"}
                         for i,year in enumerate((2018,2019,2020),1)]}

    def sign_packet(self,b,rehash=True):
        if rehash:
            b["packet"]["artifacts"]=[artifact(row["kind"],row["seal_sha256"],row["created_utc"],row["payload"])
                                      for row in b["packet"]["artifacts"]]
        b["review"]=self.sign(review_claims(b["seal"],b["trust"],b["expected_freeze_sha256"],
                                      identity(b["packet"]),issued_utc=REVIEWED,expires_utc=EXPIRES))
        return b

    @staticmethod
    def stats(b):
        return next(row for row in b["packet"]["artifacts"] if row["kind"]=="statistics")["payload"]["scenarios"]

    def assert_blocked(self,b,reason=None):
        r=assess_fixture(**b)
        self.assertEqual(r.status,"blocked")
        self.assertFalse(r.fixture_criteria_met)
        self.assertFalse(r.research_accepted or r.trading_authorized or r.holdout_authorized or r.paper_authorized)
        self.assertIsNone(r.selected_candidate)
        if reason is not None:
            self.assertIn(reason,r.reasons)
        return r

    def test_frozen_criteria_and_positive_fixture_never_authorizes(self):
        self.assertEqual(identity(criteria()),"753c68116958f355d9e846bbe135673194bc2a1ec65525063d6df2cfaec3f3b3")
        for context in (False,True):
            b=self.make(context)
            r=assess_fixture(**b)
            self.assertEqual(r.status,"fixture_criteria_met")
            self.assertTrue(r.fixture_criteria_met)
            self.assertEqual(r.seal_sha256,identity(b["seal"]))
            self.assertEqual(r.packet_sha256,identity(b["packet"]))
            self.assertFalse(r.trading_authorized or r.research_accepted or r.holdout_authorized or r.paper_authorized)
            self.assertIsNone(r.selected_candidate)
            with self.assertRaises(FrozenInstanceError):
                r.fixture_criteria_met=False

    def test_requires_external_freeze_and_trust_pins(self):
        b=self.make()
        self.assert_blocked({**b,"expected_freeze_sha256":"f"*64},"external freeze checkpoint mismatch")
        self.assert_blocked({**b,"expected_trust_sha256":"f"*64},"external trust checkpoint mismatch")
        self.assert_blocked({**b,"expected_freeze_sha256":None})

    def test_identity_and_criteria_cannot_change_after_freeze(self):
        b=self.make()
        for key in ("implementation_sha256","registration_sha256","data_sha256","calendar_sha256",
                    "cost_sha256","benchmark_sha256","criteria_sha256"):
            changed=copy.deepcopy(b)
            changed["seal"][key]=digest("new")
            self.assert_blocked(changed)
        changed=copy.deepcopy(b)
        changed["seal"]["candidate"]["confirmation"]="close_break_activity_range"
        changed["seal"]["candidate_sha256"]=identity(changed["seal"]["candidate"])
        self.assert_blocked(changed,"signed claims mismatch")

    def test_historical_or_restricted_scope_denied_before_signature_verification(self):
        b=self.make()
        for updates in ({"synthetic_only":False},{"development_end_exclusive":"2025-02-01"},
                        {"development_start":"2016-11-30"},{"trial_id":"live-trial"}):
            changed=copy.deepcopy(b)
            changed["seal"].update(updates)
            with patch("autotrader.pullback_acceptance._verify_signature") as verify:
                self.assert_blocked(changed)
                verify.assert_not_called()

    def test_requires_both_exact_ed25519_signatures_and_distinct_roles(self):
        b=self.make()
        for phase in ("freeze","review"):
            changed=copy.deepcopy(b)
            changed[phase]["signatures"].pop("reviewer")
            self.assert_blocked(changed)
            changed=copy.deepcopy(b)
            changed[phase]["signatures"]["reviewer"]=changed[phase]["signatures"]["proposer"]
            changed["expected_freeze_sha256"]=identity(changed["freeze"])
            self.assert_blocked(changed,"invalid fixture review signature")
        changed=copy.deepcopy(b)
        keys=list(changed["trust"]["keys"].values())
        keys[1]["principal"]=keys[0]["principal"]
        changed["expected_trust_sha256"]=identity(changed["trust"])
        self.assert_blocked(changed,"role and principal separation required")

    def test_revoked_keys_reject_even_newly_signed_claims(self):
        b=self.make()
        b["trust"]["revoked"]=[next(iter(b["trust"]["keys"]))]
        b["expected_trust_sha256"]=identity(b["trust"])
        b["freeze"]=self.sign(freeze_claims(b["seal"],b["trust"],issued_utc=FROZEN,expires_utc=EXPIRES))
        b["expected_freeze_sha256"]=identity(b["freeze"])
        self.assert_blocked(b,"fixture signer revoked")

    def test_expired_future_or_replayed_wrong_phase_review(self):
        b=self.make()
        self.assert_blocked({**b,"now_utc":EXPIRES},"signature not yet valid or expired")
        self.assert_blocked({**b,"now_utc":FINISHED},"signature not yet valid or expired")
        self.assert_blocked({**b,"review":b["freeze"]})

    def test_run_chronology_and_freeze_validity_at_run_start(self):
        b=self.make()
        changed=copy.deepcopy(b)
        changed["packet"]["run_started_utc"]=FROZEN
        self.assert_blocked(self.sign_packet(changed),"invalid freeze/run/review chronology")
        changed=copy.deepcopy(b)
        changed["packet"]["run_finished_utc"]="2026-12-22T09:03:01Z"
        self.assert_blocked(self.sign_packet(changed),"invalid freeze/run/review chronology")
        changed=copy.deepcopy(b)
        changed["freeze"]=self.sign(freeze_claims(changed["seal"],changed["trust"],
                                        issued_utc=FROZEN,expires_utc=STARTED))
        changed["expected_freeze_sha256"]=identity(changed["freeze"])
        changed["packet"]["freeze_sha256"]=changed["expected_freeze_sha256"]
        self.assert_blocked(self.sign_packet(changed),"signature not yet valid or expired")

    def test_digest_tampering_and_post_review_wrong_report(self):
        b=self.make()
        changed=copy.deepcopy(b)
        changed["packet"]["artifacts"][0]["payload"]["checks"]["holdout_sealed"]=False
        self.assert_blocked(changed,"artifact digest mismatch")
        changed=copy.deepcopy(b)
        changed["packet"]["artifacts"][0]=artifact("governance",identity(changed["seal"]),FINISHED,
                                   {"checks":{k:True for k in dict(CHECKS)["governance"]}})
        changed["packet"]["artifacts"][0]["created_utc"]=REVIEWED
        changed["packet"]["artifacts"][0]=artifact("governance",identity(changed["seal"]),REVIEWED,
                                   changed["packet"]["artifacts"][0]["payload"])
        self.assert_blocked(changed,"signed claims mismatch")

    def test_missing_duplicate_unqualified_and_wrong_typed_evidence(self):
        b=self.make()
        for mode in ("missing","duplicate","unqualified","wrong_type"):
            changed=copy.deepcopy(b)
            rows=changed["packet"]["artifacts"]
            if mode=="missing":
                rows.pop()
            elif mode=="duplicate":
                rows[-1]=copy.deepcopy(rows[0])
            elif mode=="unqualified":
                rows[0]["payload"]["checks"]["holdout_sealed"]=False
            else:
                rows[0]["payload"]["checks"]["holdout_sealed"]=1
            r=self.assert_blocked(self.sign_packet(changed))
            if mode=="unqualified":
                self.assertIn("governance:holdout_sealed:unverified",r.reasons)

    def test_evidence_wrong_seal_or_created_before_completion(self):
        b=self.make()
        for key,value in (("seal_sha256",digest("another")),("created_utc",STARTED)):
            changed=copy.deepcopy(b)
            changed["packet"]["artifacts"][0][key]=value
            self.assert_blocked(self.sign_packet(changed),"evidence seal or chronology mismatch")

    def test_negative_and_inconclusive_stress_receipts_block_even_when_signed(self):
        b=self.make()
        for scenario in (1,2):
            changed=copy.deepcopy(b)
            row=self.stats(changed)[scenario]
            row["net_r"]="-6/1"
            row["lower_total_r"]="-7/1"
            row["benchmark_delta_r"]="-8/1"
            for fold in row["folds"]:
                fold["net_r"]="-2/1"
            r=self.assert_blocked(self.sign_packet(changed))
            self.assertIn(row["name"]+":negative_or_inconclusive",r.reasons)
        for key,value in (("lower_total_r","0/1"),("adjusted_p","1/10")):
            changed=copy.deepcopy(b)
            self.stats(changed)[0][key]=value
            self.assert_blocked(self.sign_packet(changed),"base:negative_or_inconclusive")

    def test_sample_drawdown_and_unresolved_exposure_block(self):
        b=self.make()
        changed=copy.deepcopy(b)
        row=self.stats(changed)[0]
        row["trades"]=3
        for fold in row["folds"]:
            fold["trades"]=1
        self.assert_blocked(self.sign_packet(changed),"base:insufficient_sample")
        for field,value,reason in (("max_drawdown_r","51/10","base:drawdown_limit"),
                                   ("unresolved",1,"base:unresolved_exposure")):
            changed=copy.deepcopy(b)
            self.stats(changed)[0][field]=value
            self.assert_blocked(self.sign_packet(changed),reason)

    def test_exact_numeric_reconciliation_and_no_weak_benchmark(self):
        b=self.make()
        for field,value in (("trades",31),("net_r","6.0"),("adjusted_p","2/1"),
                            ("benchmark_delta_r","5/1"),("max_drawdown_r","-1/1"),
                            ("lower_total_r","7/1")):
            changed=copy.deepcopy(b)
            self.stats(changed)[0][field]=value
            self.assert_blocked(self.sign_packet(changed))
        changed=copy.deepcopy(b)
        row=self.stats(changed)[0]
        row["benchmark_net_r"]="6/1"
        row["benchmark_delta_r"]="0/1"
        self.assert_blocked(self.sign_packet(changed),"base:no_benchmark_edge")

    def test_fold_overlap_restricted_date_and_missing_scenario(self):
        b=self.make()
        for mode in ("overlap","restricted","missing"):
            changed=copy.deepcopy(b)
            rows=self.stats(changed)
            if mode=="overlap":
                rows[0]["folds"][1]["start"]="2018-02-01"
            elif mode=="restricted":
                rows[0]["folds"][-1]["end_exclusive"]="2025-02-01"
            else:
                rows.pop()
            self.assert_blocked(self.sign_packet(changed))

    def test_context_requires_extra_qualification_and_positive_paired_delta(self):
        b=self.make(context=True)
        changed=copy.deepcopy(b)
        changed["packet"]["artifacts"].pop()
        self.assert_blocked(self.sign_packet(changed),"missing or unexpected evidence kind")
        changed=copy.deepcopy(b)
        row=self.stats(changed)[0]
        row.update(benchmark_net_r="7/1",benchmark_delta_r="-1/1",paired_delta_r="-1/1")
        self.assert_blocked(self.sign_packet(changed),"base:no_incremental_context_edge")
        changed=copy.deepcopy(b)
        self.stats(changed)[0]["paired_delta_r"]="1/1"
        self.assert_blocked(self.sign_packet(changed),"paired context delta mismatch")

    def test_generated_comparison_reports_not_accepted_as_promotion_evidence(self):
        b=self.make()
        for report in ({"synthetic_only":True,"comparison_complete":True,"matrix":[],
                        "research_accepted":False,"selected_candidate":None},
                       {"synthetic_only":True,"comparison_complete":True,"results":[],
                        "research_accepted":False,"selected_candidate":None}):
            self.assert_blocked({**b,"packet":report},"unexpected fixture fields")

    def test_verifier_unavailable_cannot_fail_open(self):
        b=self.make()
        with patch("autotrader.pullback_acceptance.subprocess.run",side_effect=FileNotFoundError):
            self.assert_blocked(b,"unverified_fixture_evidence")

    def test_plain_bounded_snapshot_rejects_non_json_cycles_and_oversized_input(self):
        b=self.make()
        for value in ((1,2),float("nan"),"x"*2049,10**19):
            changed=copy.deepcopy(b)
            changed["packet"]["artifacts"][0]["payload"]["checks"]["branch_protection"]=value
            self.assert_blocked(changed,"invalid plain fixture snapshot value")
        changed=copy.deepcopy(b)
        changed["packet"]["artifacts"].append(changed["packet"])
        self.assert_blocked(changed,"fixture snapshot exceeds bounds")

    def test_original_packet_mutation_during_verification_does_not_alter_snapshot(self):
        from autotrader import pullback_acceptance as module
        b=self.make()
        verify=module._verify_signature
        def mutate(*args):
            self.stats(b)[0]["net_r"]="-100/1"
            return verify(*args)
        with patch.object(module,"_verify_signature",side_effect=mutate):
            result=assess_fixture(**b)
        self.assertTrue(result.fixture_criteria_met)
        self.assertFalse(result.research_accepted)
        self.assertFalse(result.trading_authorized)
        self.assert_blocked(b)
