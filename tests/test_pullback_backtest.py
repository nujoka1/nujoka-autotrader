"""Only generated fixtures and disposable local test signers."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import test_pullback_disk_pipeline as helpers
from autotrader import pullback_backtest as bt
from autotrader.paper_release_policy import identity


class AdmissionTests(TestCase):
    def test_reject_before_tape_or_runtime(self):
        ref = bt.capital.CapitalRef(Path("unused"), "0"*64, True, True, "regular")
        invalid = [(m, 0) for m in (date(2016, 11, 1), date(2025, 1, 1), date(2021, 2, 2),
                                    date(2021, 3, 1), "2021-02", None)]
        invalid.extend((bt.MONTH, i) for i in (False, True, -1, 3, "0"))
        with patch.object(bt.pullback_scan, "replay", side_effect=AssertionError("data access")):
            for month, scenario in invalid:
                with self.subTest(month=month, scenario=scenario), self.assertRaises(ValueError):
                    bt.run(month=month, scenario=scenario, roots=(), journal=None, account_ref=ref,
                           trust=None, expected_trust_sha256=None, review_plan=self.fail,
                           retain_receipt=self.fail)


class AdapterTests(TestCase):
    setUpClass = classmethod(helpers.DiskPipelineTests.setUpClass.__func__)
    setUp = helpers.DiskPipelineTests.setUp
    directory = helpers.DiskPipelineTests.directory
    signed = helpers.DiskPipelineTests.signed
    journal = helpers.DiskPipelineTests.journal
    args = helpers.DiskPipelineTests.args
    fixture = helpers.DiskPipelineTests.fixture

    def test_repeatability_across_storage_and_fresh_accounts(self):
        memory = bt.run(month=bt.MONTH, **self.args())
        reader, _, _ = self.fixture(0)
        with patch.object(bt.pullback_scan, "_partition", reader):
            disk = bt.run(month=bt.MONTH, **self.args())
        self.assertNotEqual(memory["receipt_sha256"], disk["receipt_sha256"])
        self.assertNotEqual(memory["tape_sha256"], disk["tape_sha256"])
        self.assertEqual(memory["summary"], disk["summary"])
        self.assertEqual(memory["summary_sha256"], identity(disk["summary"]))
        self.assertEqual(disk["receipt_sha256"], [item[2] for item in self.saved])

    def test_accounting_and_scenario_binding(self):
        results = []
        for index in range(3):
            result = bt.run(month=bt.MONTH, **self.args(index))
            s = result["summary"]
            self.assertEqual(result["summary_sha256"], identity(s))
            self.assertEqual((s["wins"], s["losses"], s["flat"], s["rejected"]), (1, 2, 0, 1))
            self.assertEqual(Decimal(s["gross_usd"]) - Decimal(s["commission_usd"])
                             - Decimal(s["financing_usd"]), Decimal(s["net_usd"]))
            self.assertEqual(Decimal(s["closing_usd"]), 2500 + Decimal(s["net_usd"]))
            self.assertGreater(Decimal(s["max_settled_drawdown_usd"]), 0)
            self.assertTrue(s["synthetic_only"])
            self.assertFalse(any(s[k] for k in ("historical_authorized", "research_accepted",
                                                "dataset_provenance_verified", "trading_authorized",
                                                "paper_authorized")))
            results.append(s)
        self.assertEqual(results[0]["logical_tape_sha256"], results[2]["logical_tape_sha256"])
        self.assertEqual(len({s["scenario_sha256"] for s in results}), 3)

    def test_changed_quote_denied_before_plan(self):
        args = self.args()
        original = bt.pullback_scan.replay("regular", 0)
        first = original.events[0]
        changed = replace(original, events=(replace(first, ask_points=first.ask_points+1),)
                          + original.events[1:])
        with patch.object(bt.pullback_scan, "replay", return_value=changed), self.assertRaisesRegex(
                ValueError, "unexpected generated data"):
            bt.run(month=bt.MONTH, **args)
        self.assertFalse((args["roots"][0] / "plan.json").exists())
        self.assertFalse(self.saved)

    def test_changed_binding_never_sent_to_signers(self):
        args = self.args()
        original = bt.pullback_scan.replay("regular", 0)
        changed = replace(original, evidence=dict(original.evidence, extra=True))
        args["review_plan"] = lambda plan: self.fail("unexpected signature request")
        with patch.object(bt.pullback_scan, "replay", side_effect=[original, changed]), self.assertRaisesRegex(
                ValueError, "changed plan input"):
            bt.run(month=bt.MONTH, **args)
        self.assertFalse((args["account_ref"].root / "0.begin").exists())
        self.assertFalse(self.saved)
