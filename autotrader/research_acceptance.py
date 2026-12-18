"""Fail-closed development screening; never authorizes live trading."""
import argparse
import json
from datetime import date
from fractions import Fraction
from pathlib import Path

from .execution_stress import publish
from .robustness import evaluate

POLICY = {
    "version": "development_screen_v1",
    "train_months": 24, "test_months": 6, "minimum_training_trades": 30,
    "minimum_assessment_folds": 4, "minimum_assessment_months": 24,
    "minimum_closed_trades_per_condition": 200,
    "baseline_minimum_profit_factor": "11/10",
    "stress_minimum_profit_factor": "1",
    "minimum_positive_fold_fraction_baseline": "2/3",
    "minimum_positive_fold_fraction_stress": "1/2",
    "minimum_net_to_stitched_closed_drawdown": "1",
}
# These are conservative engineering screening choices, not calibrated
# statistical or investment thresholds. Missing independent evidence blocks
# acceptance regardless of the descriptive development screen.
BLOCKERS = (
    "independent_calendar_and_raw_data_reconciliation",
    "independent_untouched_holdout_status_and_evaluation",
    "continuous_capital_accounting_and_risk_validation",
    "broker_execution_cost_calibration_and_recovery_validation",
    "statistical_uncertainty_and_multiple_testing_assessment",
)


def screen(result):
    if (result["protocol"] != "rolling_development_robustness_v1"
            or result["train_months"] != POLICY["train_months"]
            or result["test_months"] != POLICY["test_months"]
            or result["minimum_training_trades"] != POLICY["minimum_training_trades"]
            or any(result[k] is not False for k in
                   ("research_accepted", "calendar_reconciled", "capital_accounting",
                    "holdout_executed", "continuous_replay"))):
        raise ValueError("incompatible development assessment")
    folds = result["folds"]
    gates = []

    def gate(name, passed, observed, required, category):
        gates.append({"name": name, "passed": bool(passed), "observed": observed,
                      "required": required, "category": category})

    gate("assessment_folds", len(folds) >= 4, len(folds), 4, "sample")
    months = len(result["assessment_months"])
    gate("assessment_months", months >= 24, months, 24, "sample")
    for mode, pf_min, positive_min in (
            ("BASE", Fraction(11, 10), Fraction(2, 3)),
            ("COMBINED", Fraction(1), Fraction(1, 2))):
        metrics = result["selected_assessment"][mode]
        count = metrics["trades"]
        net = metrics["realized_points"]
        gain = metrics["gross_winning_net_points"]
        loss = metrics["gross_losing_net_points"]
        drawdown = metrics["stitched_closed_trade_drawdown_points"]
        positive = sum(f["assessment"][mode]["realized_points"] > 0 for f in folds)
        gate(mode+"/closed_trades", count >= 200, count, 200, "sample")
        gate(mode+"/positive_net", net > 0, net, ">0 points", "performance")
        # Undefined PF from zero losing observations is not positive evidence.
        gate(mode+"/profit_factor", loss > 0 and Fraction(gain, loss) >= pf_min,
             metrics["profit_factor"], str(pf_min), "performance")
        gate(mode+"/positive_folds", bool(folds) and Fraction(positive, len(folds)) >= positive_min,
             {"positive": positive, "total": len(folds)}, str(positive_min), "performance")
        gate(mode+"/net_vs_closed_drawdown", net > 0 and net >= drawdown,
             {"net_points": net, "drawdown_points": drawdown}, "net >= drawdown and net > 0", "performance")
        gate(mode+"/unresolved_month_ends", metrics["months_with_open_positions"] == 0,
             metrics["months_with_open_positions"], 0, "unresolved")
    insufficient = any(not g["passed"] and g["category"] in ("sample", "unresolved") for g in gates)
    failed = any(not g["passed"] for g in gates)
    return {
        "protocol": "research_acceptance_screen_v1",
        "policy": POLICY,
        "development_status": ("insufficient_evidence" if insufficient else
                               "screen_failed" if failed else "screen_passed"),
        "gates": gates,
        "acceptance_status": "not_accepted",
        "blocking_evidence": list(BLOCKERS),
        "research_accepted": False, "live_trading_authorized": False,
        "development_assessment": result,
    }


def run(source, start, end):
    # Derive all metrics from monthly reports, never accept an edited summary.
    return screen(evaluate(source, start, end, train=24, test=6, minimum_trades=30))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    destination = a.output.resolve()
    if destination.exists() or a.source.resolve() in destination.parents:
        parser.error("choose a new output file outside monthly reports")
    result = run(a.source, a.start, a.end)
    publish(destination, result)
    print(json.dumps({k: result[k] for k in ("development_status", "acceptance_status", "blocking_evidence")}))


if __name__ == "__main__":
    main()
