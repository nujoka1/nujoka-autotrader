"""Offline, independent monthly execution stress replays; no broker access."""
import argparse
import calendar
import json
import os
import tempfile
from dataclasses import replace
from datetime import date
from pathlib import Path

from .experiments import configs, summary
from .incremental_scheduler import fingerprint
from .research_replay import run_many
from .warehouse import sha

# Absolute increments in price points and milliseconds, not calibrated
# probabilities. Preserve entry spread cap and expiry to expose missed fills.
SCENARIOS = {
    "BASE": (0, 0, 0, 0),
    "COMMISSION": (10, 0, 0, 0),
    "SLIPPAGE": (0, 3, 0, 0),
    "LATENCY": (0, 0, 400, 0),
    "SPREAD": (0, 0, 0, 10),
    "COMBINED": (10, 3, 400, 10),
}


def scenario_configs():
    variants, spreads = {}, {}
    for candidate, (lookback, stop, target, costs, regime, direction) in configs().items():
        # EXP-002-STRESS is already represented by EXP-002/COMMISSION.
        if candidate == "EXP-002-STRESS":
            continue
        for scenario, (commission, slip, latency, spread) in SCENARIOS.items():
            key = candidate + "/" + scenario
            variants[key] = (lookback, stop, target,
                             replace(costs, commission_points=costs.commission_points+commission,
                                     slippage_points=costs.slippage_points+slip,
                                     latency_ms=costs.latency_ms+latency),
                             regime, direction)
            spreads[key] = spread
    return variants, spreads


def metrics(item, baseline):
    value = summary(item)
    base = summary(baseline)
    result = item["result"]
    # Algebraic threshold on the realized fixed trade sample only.
    # Negative expectancy has no nonnegative break-even extra charge.
    value["break_even_extra_points_per_closed_trade"] = (
        value["expectancy_points"] if value["trades"] and value["net_points"] >= 0 else None
    )
    value["delta_realized_points_vs_base"] = value["net_points"] - base["net_points"]
    value["delta_closed_trades_vs_base"] = value["trades"] - base["trades"]
    for key in ("expired_entries", "ignored_signals", "future_signals",
                "pending_entry", "pending_exit"):
        value[key] = result[key]
    return value


def run(warehouse, candles, month):
    if month.day != 1 or not date(2016, 12, 1) <= month < date(2025, 1, 1):
        raise ValueError("month-aligned development data only")
    last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
    manifest_paths = (warehouse / "manifest.json", candles / "manifest.json")
    manifests = [sha(p) for p in manifest_paths]
    implementation = fingerprint(True)
    variants, spreads = scenario_configs()
    reports = run_many(warehouse, candles, variants, extra_spread_points=spreads)
    if reports.keys() != variants.keys():
        raise ValueError("stress candidate mismatch")
    if any(r["start"] != month.isoformat() or r["end_inclusive"] != last.isoformat()
           or r["ticks"] <= 0 for r in reports.values()):
        raise ValueError("stress input month mismatch")
    if [sha(p) for p in manifest_paths] != manifests or fingerprint(True) != implementation:
        raise ValueError("stress provenance changed during replay")
    return {
        "protocol": "execution_stress_v1",
        "month": month.strftime("%Y-%m"),
        "implementation_sha256": implementation,
        "warehouse_manifest_sha256": manifests[0],
        "candle_manifest_sha256": manifests[1],
        "validation_stage": "development",
        "research_accepted": False,
        "calendar_reconciled": False,
        "capital_accounting": False,
        "continuous_replay": False,
        "scenario_increments": {
            key: dict(zip(("commission_points", "slippage_points_per_fill",
                           "latency_ms", "extra_spread_points"), changes))
            for key, changes in SCENARIOS.items()
        },
        "reports": reports,
        "summary": {key: metrics(item, reports[key.split("/")[0] + "/BASE"])
                    for key, item in reports.items()},
    }


def publish(path, result):
    """Exclusive atomic publication; never replace prior evidence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".stress-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as file:
            json.dump(result, file, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.link(name, path)
    finally:
        os.unlink(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, type=date.fromisoformat,
                        help="first day of a complete development month")
    parser.add_argument("--warehouse-root", type=Path, required=True)
    parser.add_argument("--candle-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="separate new JSON file")
    args = parser.parse_args()
    destination = args.output.resolve()
    if destination.exists():
        parser.error("output already exists")
    if any(root.resolve() in destination.parents for root in
           (args.warehouse_root, args.candle_root)):
        parser.error("output must be outside input roots")
    key = args.month.strftime("%Y/%m")
    result = run(args.warehouse_root / key, args.candle_root / key, args.month)
    publish(destination, result)
    print(json.dumps(result["summary"], allow_nan=False))


if __name__ == "__main__":
    main()
