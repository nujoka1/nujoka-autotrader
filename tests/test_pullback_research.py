import unittest
from dataclasses import replace
from fractions import Fraction as F
from unittest.mock import patch

from autotrader.pullback_research import prepare_registration,run_registered,_metrics
from autotrader.pullback_research_protocol import (
    VARIANTS,SCENARIOS,SCENES,SPLITS,identity,specification,
)
from autotrader.pullback_research_tapes import generate
from autotrader.momentum_pullback import START_MS, END_MS


class RegistrationTests(unittest.TestCase):
    def test_frozen_candidate_budget_and_specification(self):
        self.assertEqual(identity(specification()),
                         "20e9255c0cba185b09356dfb11036b61ee0eb5affe7053678df63fca51b97f27")
        self.assertEqual((len(VARIANTS),len(SCENARIOS),len(SCENES)),(7,3,10))
        self.assertEqual(len({v.name for v in VARIANTS}),7)
        self.assertEqual(VARIANTS[0].name,"cash")
        self.assertEqual(SPLITS[0][2],SPLITS[1][1])
        self.assertEqual(SPLITS[1][2],"2025-01-01")

    def test_wrong_registration_blocks_every_case(self):
        with patch("autotrader.pullback_research._case") as replay:
            with self.assertRaisesRegex(ValueError,"registration mismatch"):
                run_registered("0"*64)
            replay.assert_not_called()

    def test_unregistered_scene_or_scenario_rejected(self):
        with self.assertRaises(ValueError):
            generate(replace(SCENES[0],day="2025-01-07"),SCENARIOS[0])
        with self.assertRaises(ValueError):
            generate(SCENES[0],replace(SCENARIOS[0],extra_quote_spread_points=18))

    def test_tape_timing_control_has_identical_prices_and_cost_stress_differs(self):
        a,b,c=(generate(SCENES[0],s) for s in SCENARIOS)
        self.assertEqual(a.sha256,c.sha256)
        self.assertNotEqual(a.sha256,b.sha256)
        self.assertEqual(a.events,c.events)
        stamps=[e.available_ms for e in a.events]
        self.assertEqual(stamps,sorted(stamps))
        self.assertTrue(all(START_MS<=t<END_MS for t in stamps))


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registration=prepare_registration()
        cls.report=run_registered(cls.registration["registration_sha256"])
        cls.cells={(r["scenario"],r["variant"]):r for r in cls.report["matrix"]}

    def test_registration_binds_sources_tapes_policy_and_all_cells(self):
        manifest=self.registration["manifest"]
        self.assertEqual(self.report["manifest"],manifest)
        self.assertEqual(identity(manifest),self.report["registration_sha256"])
        self.assertFalse(self.registration["independent_approval"])
        self.assertIn("pullback_research.py",manifest["source_sha256"])
        self.assertEqual(len(manifest["tapes"]),30)
        self.assertEqual(len(self.cells),21)
        self.assertTrue(self.report["comparison_complete"])
        self.assertFalse(self.report["trading_authorized"])
        self.assertFalse(self.report["research_accepted"])
        self.assertIsNone(self.report["selected_candidate"])
        self.assertEqual(identity({k:v for k,v in self.report.items() if k!="report_sha256"}),
                         self.report["report_sha256"])

    def test_every_variant_including_cash_compares_same_tape_ids_and_hashes(self):
        expected={s.name:tuple((r["scene_id"],r["sha256"]) for r in self.report["manifest"]["tapes"]
                             if r["scenario"]==s.name) for s in SCENARIOS}
        for (scenario,variant),cell in self.cells.items():
            actual=tuple((r["scene_id"],r["tape_sha256"]) for r in cell["cases"])
            self.assertEqual(actual,expected[scenario])
            self.assertEqual(cell["overall"]["opportunities"],10)
            self.assertEqual(sum(cell["overall"]["states"].values()),10)
            self.assertTrue(cell["overall"]["complete"])

    def test_cash_zero_and_zero_sample_expectancy_undefined(self):
        for scenario in SCENARIOS:
            c=self.cells[(scenario.name,"cash")]["overall"]
            self.assertEqual((c["trades"],c["realized_net_usd"],c["realized_max_drawdown_usd"]),(0,"0","0"))
            self.assertIsNone(c["net_expectancy_r"])
            self.assertIsNone(c["profit_factor"])

    def test_cost_and_latency_rerun_execution_and_sizing(self):
        a,b,c=(self.cells[(s.name,"primary")] for s in SCENARIOS)
        first=[v["cases"][0]["trade"] for v in (a,b,c)]
        self.assertNotEqual(first[0]["commission_usd"],first[1]["commission_usd"])
        self.assertNotEqual(first[0]["stressed_loss_usd"],first[1]["stressed_loss_usd"])
        self.assertGreater(first[2]["entry_ms"],first[0]["entry_ms"])
        self.assertGreater(first[2]["exit_ms"],first[0]["exit_ms"])
        self.assertNotEqual(first[2]["entry_points"],first[0]["entry_points"])
        self.assertNotEqual(first[2]["exit_points"],first[0]["exit_points"])
        self.assertNotEqual(a["overall"]["realized_net_usd"],c["overall"]["realized_net_usd"])

    def test_single_factor_ablations_and_news_are_exercised(self):
        def by_day(variant,day):
            return next(r for r in self.cells[("base",variant)]["cases"] if r["scene_id"]==day)
        self.assertEqual(by_day("primary","2021-01-19")["status"],"closed")
        self.assertEqual(by_day("overlap","2021-01-19")["status"],"no_completed_entry")
        self.assertEqual(by_day("high_only","2018-01-16")["regime"],"high")
        self.assertEqual(by_day("high_only","2018-01-16")["status"],"closed")
        self.assertEqual(by_day("high_only","2019-01-15")["status"],"no_completed_entry")
        self.assertEqual(by_day("activity_range","2019-01-15")["status"],"entry_rejected")
        self.assertEqual(by_day("primary","2020-01-14")["reason"],"news_formation_blocked")
        self.assertEqual(by_day("primary","2023-01-17")["reason"],"news_formation_unverified")
        a=by_day("primary","2024-01-23")["trade"]
        b=by_day("momentum_exit","2024-01-23")["trade"]
        self.assertEqual((a["exit_reason"],b["exit_reason"]),("target","m5_momentum_loss"))
        self.assertLess(b["exit_ms"],a["exit_ms"])
        self.assertNotEqual(a["net_usd"],b["net_usd"])

    def test_loss_state_not_reset_at_split_and_negative_cells_retained(self):
        for s in SCENARIOS:
            c=self.cells[(s.name,"two_loss_latch")]
            self.assertEqual(c["overall"]["trades"],2)
            self.assertEqual(c["by_split"]["validation_fixture"]["trades"],0)
            self.assertLess(F(c["overall"]["realized_net_usd"]),0)
            self.assertTrue(all(r["reason"]=="loss_consecutive_loss_latch"
                                for r in c["cases"][2:]))

    def test_exact_after_cost_pips_r_and_realized_chronological_drawdown(self):
        c=self.cells[("base","primary")]
        trades=[r["trade"] for r in c["cases"] if r["trade"] is not None]
        balance=peak=dd=F(0)
        for t in trades:
            net=F(t["net_usd"])
            self.assertEqual(net,F(t["gross_usd"])-F(t["commission_usd"])-F(t["financing_debit_usd"]))
            self.assertEqual(F(t["net_pips"]),net/F(t["units"])*10000)
            self.assertEqual(F(t["net_r"]),net/F(t["initial_price_risk_usd"]))
            balance+=net
            peak=max(peak,balance)
            dd=max(dd,peak-balance)
        overall=c["overall"]
        self.assertEqual(F(overall["realized_net_usd"]),balance)
        self.assertEqual(F(overall["realized_max_drawdown_usd"]),dd)
        self.assertEqual(F(overall["net_expectancy_usd"]),balance/len(trades))
        self.assertEqual(F(overall["net_expectancy_r"]),sum(F(t["net_r"]) for t in trades)/len(trades))

    def test_groups_account_for_every_opportunity_and_net(self):
        for cell in self.cells.values():
            for name in ("by_year","by_regime","by_session","by_split"):
                group=cell[name]
                self.assertEqual(sum(x["opportunities"] for x in group.values()),10)
                self.assertEqual(sum(x["trades"] for x in group.values()),cell["overall"]["trades"])
                self.assertEqual(sum(F(x["realized_net_usd"]) for x in group.values()),
                                 F(cell["overall"]["realized_net_usd"]))

    def test_incomplete_or_duplicate_rows_cannot_look_like_valid_performance(self):
        c=self.cells[("base","primary")]
        row=c["cases"][0]
        incomplete={**c["cases"][1],"status":"unresolved_exposure","trade":None}
        result=_metrics([row,incomplete])
        self.assertFalse(result["complete"])
        self.assertIsNone(result["net_expectancy_r"])
        with self.assertRaises(ValueError):
            _metrics([row,row])
        with self.assertRaises(ValueError):
            _metrics([{**row,"trade":None}])
