"""Bounded offline parameter sensitivity and rolling development assessment."""
import argparse
import calendar
import json
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

from .execution_stress import publish
from .experiment_aggregation import _monthly, _pooled
from .experiment_registry import canonical, digest, sha256
from .experiments import configs
from .incremental_scheduler import fingerprint
from .qdm_bulk import months
from .research_replay import run_many
from .walk_forward import folds, START, END
from .warehouse import sha

# One factor at a time, centered on the two frozen bidirectional candidates.
VARIATIONS = {
    "center": (20, 100, 200),
    "lookback-low": (15, 100, 200),
    "lookback-high": (25, 100, 200),
    "stop-low": (20, 75, 200),
    "stop-high": (20, 125, 200),
    "target-low": (20, 100, 150),
    "target-high": (20, 100, 250),
}


def matrix():
    variants, spreads = {}, {}
    for candidate in ("EXP-001", "EXP-002"):
        _, _, _, costs, regime, direction = configs()[candidate]
        for variation, (lookback, stop, target) in VARIATIONS.items():
            key = candidate + "/" + variation
            for mode in ("BASE", "COMBINED"):
                name = key + "/" + mode
                stressed = mode == "COMBINED"
                c = replace(costs, commission_points=costs.commission_points+10,
                            slippage_points=costs.slippage_points+3,
                            latency_ms=costs.latency_ms+400) if stressed else costs
                variants[name] = (lookback, stop, target, c, regime, direction)
                spreads[name] = 10 if stressed else 0
    return variants, spreads


def _month_bounds(month):
    if month.day != 1 or not START <= month < END:
        raise ValueError("month-aligned development data only")
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def _validate(report, first, last):
    variants, spreads = matrix()
    if (report["protocol"] != "robustness_month_v1"
            or report["month"] != first.strftime("%Y-%m")
            or any(report[k] is not False for k in
                   ("research_accepted", "calendar_reconciled", "capital_accounting"))
            or report["reports"].keys() != variants.keys()):
        raise ValueError("invalid robustness month")
    for k in ("implementation_sha256", "warehouse_manifest_sha256", "candle_manifest_sha256"):
        digest(report[k])
    sources = set()
    rows = {}
    for key, (lookback, stop, target, costs, regime, direction) in variants.items():
        item = report["reports"][key]
        expected = {"lookback": lookback, "stop_points": stop, "target_points": target,
                    "costs": asdict(costs), "regime_filter": regime, "direction": direction,
                    "strategy": "m15_mid_breakout_regime_v1" if regime else "m15_mid_breakout_v1",
                    "extra_spread_points": spreads[key], "start": first.isoformat(),
                    "end_inclusive": last.isoformat(), "research_accepted": False,
                    "calendar_reconciled": False, "capital_accounting": False}
        if any(canonical(item[k]) != canonical(v) for k, v in expected.items()):
            raise ValueError("robustness configuration mismatch: " + key)
        if type(item["ticks"]) is not int or item["ticks"] <= 0:
            raise ValueError("invalid tick count")
        sources.add((item["ticks"], digest(item["tick_sha256"]), digest(item["candle_sha256"])))
        rows[key] = _monthly(item, first, last)
    if len(sources) != 1:
        raise ValueError("mixed robustness input provenance")
    return rows


def run_month(warehouse, candles, month):
    last = _month_bounds(month)
    paths = (warehouse / "manifest.json", candles / "manifest.json")
    before = [sha(p) for p in paths]
    implementation = fingerprint(True)
    variants, spreads = matrix()
    items = run_many(warehouse, candles, variants, extra_spread_points=spreads)
    if [sha(p) for p in paths] != before or fingerprint(True) != implementation:
        raise ValueError("robustness provenance changed during replay")
    result = {"protocol": "robustness_month_v1", "month": month.strftime("%Y-%m"),
              "implementation_sha256": implementation,
              "warehouse_manifest_sha256": before[0], "candle_manifest_sha256": before[1],
              "research_accepted": False, "calendar_reconciled": False,
              "capital_accounting": False, "reports": items}
    _validate(result, month, last)
    return result


def _cash(month):
    return [], {"month": month, "trades": 0, "realized_points": 0, "marked_points": 0,
                "monthly_marked_drawdown_points": 0, "open_position": False}


def _choose(rows, training, minimum_trades):
    """Score only training rows. Cash wins nonpositive scores and ties."""
    candidates = sorted({key.rsplit("/", 1)[0] for key in rows[training[0]]})
    scores = {}
    selected, best = "cash", 0
    # Prefer the center at equal positive scores, then lexicographic IDs.
    candidates.sort(key=lambda k: (not k.endswith("/center"), k))
    for candidate in candidates:
        sample = [rows[m][candidate + "/BASE"] for m in training]
        count = sum(len(p) for p, _ in sample)
        net = sum(sum(p) for p, _ in sample)
        scores[candidate] = {"closed_trades": count, "realized_points": net,
                             "eligible": count >= minimum_trades}
        if count >= minimum_trades and net > best:
            selected, best = candidate, net
    return selected, scores


def evaluate(root, start, end, train=24, test=6, minimum_trades=30):
    if not START <= start < end <= END:
        raise ValueError("development data only")
    if type(minimum_trades) is not int or minimum_trades < 1:
        raise ValueError("invalid minimum trade count")
    intervals = list(months(start, end))
    sequence = [first.strftime("%Y-%m") for first, _ in intervals]
    windows = list(folds(sequence, train, test))
    if not windows:
        raise ValueError("insufficient contiguous development months")
    rows, receipts, implementations = {}, {}, set()
    for first, last in intervals:
        key = first.strftime("%Y-%m")
        data = (root / (key + ".json")).read_bytes()
        report = json.loads(data)
        rows[key] = _validate(report, first, last)
        receipts[key] = sha256(data)
        implementations.add(report["implementation_sha256"])
    if len(implementations) != 1:
        raise ValueError("mixed implementation fingerprints")
    records, selected_rows, benchmarks = [], {"BASE": [], "COMBINED": []}, {}
    for training, testing in windows:
        chosen, scores = _choose(rows, training, minimum_trades)
        results = {}
        for mode in selected_rows:
            sample = [(_cash(m) if chosen == "cash" else rows[m][chosen + "/" + mode])
                      for m in testing]
            selected_rows[mode].extend(sample)
            results[mode] = _pooled(sample)
            for candidate in ("EXP-001", "EXP-002"):
                key = candidate + "/center/" + mode
                benchmarks.setdefault(key, []).extend(rows[m][key] for m in testing)
        training_points = 0 if chosen == "cash" else scores[chosen]["realized_points"]
        records.append({"training": training, "testing": testing, "selected": chosen,
                        "training_scores": scores, "assessment": results,
                        "positive_training_nonpositive_assessment": (
                            training_points > 0 and results["BASE"]["realized_points"] <= 0)})
    # Full-range sensitivity is descriptive, never used by the fold selector.
    sensitivity = {key: _pooled([rows[m][key] for m in sequence])
                   for key in next(iter(rows.values()))}
    for key, result in sensitivity.items():
        candidate, _, mode = key.split("/")
        center = sensitivity[candidate + "/center/" + mode]
        result["delta_realized_points_vs_center"] = result["realized_points"] - center["realized_points"]
    assessed = [m for _, testing in windows for m in testing]
    return {"protocol": "rolling_development_robustness_v1",
            "implementation_sha256": next(iter(implementations)),
            "report_sha256_by_month": receipts,
            "train_months": train, "test_months": test, "minimum_training_trades": minimum_trades,
            "folds": records, "assessment_months": assessed,
            "positive_training_nonpositive_assessment_folds": sum(
                f["positive_training_nonpositive_assessment"] for f in records),
            "unused_tail_months": sequence[sequence.index(assessed[-1])+1:],
            "selected_assessment": {k: _pooled(v) for k, v in selected_rows.items()},
            "fixed_center_assessment": {k: _pooled(v) for k, v in benchmarks.items()},
            "full_range_descriptive_sensitivity": sensitivity,
            "cash_benchmark_realized_points": 0,
            "holdout_executed": False, "research_accepted": False,
            "calendar_reconciled": False, "capital_accounting": False,
            "continuous_replay": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    m = sub.add_parser("month")
    m.add_argument("--month", type=date.fromisoformat, required=True)
    m.add_argument("--warehouse-root", type=Path, required=True)
    m.add_argument("--candle-root", type=Path, required=True)
    m.add_argument("--output", type=Path, required=True, help="new monthly JSON file")
    e = sub.add_parser("evaluate")
    e.add_argument("--source", type=Path, required=True)
    e.add_argument("--start", type=date.fromisoformat, required=True)
    e.add_argument("--end", type=date.fromisoformat, required=True)
    e.add_argument("--train", type=int, default=24)
    e.add_argument("--test", type=int, default=6)
    e.add_argument("--minimum-training-trades", type=int, default=30)
    e.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    destination = a.output.resolve()
    roots = (a.warehouse_root, a.candle_root) if a.command == "month" else (a.source,)
    if destination.exists() or any(root.resolve() in destination.parents for root in roots):
        p.error("choose a new output file outside input roots")
    if a.command == "month":
        key = a.month.strftime("%Y/%m")
        if destination.name != a.month.strftime("%Y-%m") + ".json":
            p.error("monthly file name must be YYYY-MM.json")
        result = run_month(a.warehouse_root/key, a.candle_root/key, a.month)
    else:
        result = evaluate(a.source, a.start, a.end, a.train, a.test, a.minimum_training_trades)
    publish(destination, result)
    print(json.dumps({"protocol": result["protocol"], "output": str(destination)}))


if __name__ == "__main__":
    main()
