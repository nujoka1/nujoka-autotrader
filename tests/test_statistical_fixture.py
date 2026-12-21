"""Frozen synthetic control regression. No market or historical data access."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

from autotrader import statistical_fixture as h
from autotrader.statistical_fixture_protocol import canonical, protocol_sha256, specification


class StatisticalFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=h.evaluate()
        cls.plan=specification()

    def test_preregistered_digest_and_no_mutable_global_configuration(self):
        self.assertEqual(protocol_sha256(),
            "47823001b7c9d3800269f7adeb5590b11e16c2b8e8c1a0e6679f851a735b5f53")
        specification()["scenarios"]["baseline"]["costs"]["commission_points"]=999
        self.assertEqual(protocol_sha256(),h.EXPECTED_PROTOCOL_SHA256)

    def test_changed_protocol_rejected_before_fixture_access(self):
        with patch.object(h,"protocol_sha256",return_value="0"*64),patch.object(h,"_episodes") as gen:
            with self.assertRaisesRegex(ValueError,"protocol changed"):
                h.evaluate()
            gen.assert_not_called()

    def test_purged_chronology_and_no_embargo_reuse(self):
        seen_test=set()
        seen_embargo=set()
        for fold in self.result["folds"]:
            train,purge,test,embargo=map(set,(fold["train"],fold["purged"],fold["test"],fold["embargo"]))
            self.assertEqual(len(train),16)
            self.assertEqual(len(purge),2)
            self.assertEqual(len(test),12)
            self.assertLess(max(train),min(purge))
            self.assertLess(max(purge),min(test))
            self.assertFalse(train & seen_embargo)
            self.assertFalse(test & seen_test)
            self.assertFalse(test & seen_embargo)
            seen_test.update(test)
            seen_embargo.update(embargo)
        self.assertEqual(len(seen_test),48)
        self.assertEqual(sorted(seen_test),self.result["test_episodes"])

    def test_selection_does_not_see_test_outcomes(self):
        fold=h._folds(self.plan)[0]
        index={(r["episode"],r["scenario"]):copy.deepcopy(r)
               for r in self.result["replay_rows"]}
        before=h._selection(self.plan,fold,index)
        for i in fold["test"]:
            for scenario in self.plan["scenarios"]:
                for outcome in index[(i,scenario)]["outcomes"].values():
                    outcome["marked_points"]+=999999
        after=h._selection(self.plan,fold,index)
        self.assertEqual(before["training_scores"],after["training_scores"])
        self.assertEqual(before["selected"],after["selected"])
        self.assertNotEqual(before["test_marked_points"],after["test_marked_points"])
        self.assertEqual(self.result["selection_inference"],"descriptive_only")

    def test_cash_tie_priority(self):
        fold=h._folds(self.plan)[0]
        index={(r["episode"],r["scenario"]):copy.deepcopy(r)
               for r in self.result["replay_rows"]}
        for i in fold["train"]:
            for outcome in index[(i,"baseline")]["outcomes"].values():
                outcome["marked_points"]=0
        self.assertEqual(h._selection(self.plan,fold,index)["selected"],"cash")

    def test_fixed_family_and_every_engine_attempt_retained(self):
        self.assertEqual(self.result["family_comparisons"],4)
        self.assertEqual(set(self.result["comparisons"]),set(self.plan["comparisons"]))
        self.assertEqual(self.result["replay_attempts"],432)
        rows=self.result["replay_rows"]
        self.assertEqual(len(rows),144)
        self.assertEqual(len({(r["episode"],r["scenario"]) for r in rows}),144)
        for row in rows:
            self.assertEqual(set(row["outcomes"]),{"-1","0","1"})
            self.assertEqual(row["outcomes"]["0"]["marked_points"],0)
            self.assertFalse(row["outcomes"]["0"]["trades"])

    def test_stress_reexecutes_and_accounts_for_open_and_expired_episodes(self):
        base=self.result["comparisons"]["planted:baseline"]
        stressed=self.result["comparisons"]["planted:stress"]
        self.assertEqual((base["closed_trades"],base["open_ends"],base["expired_entries"]),(48,0,0))
        self.assertEqual((stressed["closed_trades"],stressed["open_ends"],stressed["expired_entries"]),(35,5,8))
        self.assertEqual(stressed["episodes"],35+5+8)
        self.assertEqual(stressed["pending_exits"],5)
        self.assertNotEqual(stressed["marked_total_points"],stressed["realized_total_points"])
        self.assertEqual(stressed["zero_score_episodes"],8)
        self.assertLess(stressed["marked_total_points"],base["marked_total_points"])
        # Compare actual engine entry timestamps for an unaffected episode.
        index={(r["episode"],r["scenario"]):r for r in self.result["replay_rows"]}
        b=h._outcome(index[(19,"baseline")],"planted")["trades"][0]
        s=h._outcome(index[(19,"stress")],"planted")["trades"][0]
        self.assertEqual((b["entry_ms"],s["entry_ms"]),(100,300))
        self.assertNotEqual(b["exit_ms"],s["exit_ms"])

    def test_positive_and_negative_controls_exact_results(self):
        expected={"uninformed:baseline":(-292,1024,False),
                  "uninformed:stress":(-820,988,False),
                  "planted:baseline":(2928,4,True),
                  "planted:stress":(2420,4,True)}
        for name,(total,p,detected) in expected.items():
            with self.subTest(comparison=name):
                row=self.result["comparisons"][name]
                self.assertEqual(row["marked_total_points"],total)
                self.assertEqual(row["randomization"]["adjusted_p_numerator"],p)
                self.assertEqual(row["randomization"]["adjusted_p_denominator"],1024)
                self.assertIs(row["synthetic_detected"],detected)
        self.assertTrue(self.result["controls_pass"])
        self.assertFalse(self.result["research_accepted"])
        self.assertFalse(self.result["trading_authorized"])

    def test_randomization_counts_ties_and_corrects_entire_family(self):
        pairs=[(-2,3),(-1,2)]
        draws=[(0,0),(0,1),(1,0),(1,1)]
        r=h._randomization_probability(5,pairs,draws,4)
        self.assertEqual((r["exceedances"],r["p_numerator"],r["p_denominator"]),(1,2,5))
        self.assertEqual(r["adjusted_p_numerator"],5)
        with self.assertRaises(ValueError):
            h._randomization_probability(5,pairs,[(0,)],4)

    def test_block_bootstrap_does_not_cross_fold_boundaries(self):
        folds=[{"test":[1,2]},{"test":[4,5]}]
        sums=h._block_sums([1,2,100,200],folds,2)
        self.assertEqual(sums,[3,300])
        self.assertEqual(h._bootstrap_lower(sums,[(0,0),(0,1),(1,1)],0),6)
        with self.assertRaises(ValueError):
            h._block_sums([1,2,3],folds,2)
        with self.assertRaises(ValueError):
            h._bootstrap_lower(sums,[(0,)],5)

    def test_failed_replay_aborts_family_no_partial_success(self):
        with patch.object(h,"replay",side_effect=ValueError("injected fixture fault")):
            with self.assertRaisesRegex(ValueError,"injected"):
                h.issue_receipt()

    def test_pinned_fixture_and_exact_replay_receipt(self):
        self.assertEqual(self.result["fixture_sha256"],
            "429219c5269b9a485fb0c782d8a5c5938f7178495296124cdee8c0850f92fc25")
        payload,digest=h.issue_receipt()
        self.assertEqual(digest,"330ec82d1eb27f857d4d4b699ddc327c145b796c21eaf9133f29db57cc6a3dcf")
        self.assertEqual(payload,canonical(self.result))
        self.assertIsNone(h.verify_receipt(payload,digest))

    def test_receipt_tampering_not_accepted_even_when_rehashed(self):
        payload,digest=h.issue_receipt()
        with patch.object(h,"evaluate") as reevaluate:
            with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
                h.verify_receipt(payload+b" ",digest)
            reevaluate.assert_not_called()
        data=json.loads(payload)
        data["trading_authorized"]=True
        forged=canonical(data)
        with self.assertRaisesRegex(ValueError,"replay mismatch"):
            h.verify_receipt(forged,hashlib.sha256(forged).hexdigest())
