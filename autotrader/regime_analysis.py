"""Causal entry-regime attribution for independent monthly stress replays."""
import argparse
import calendar
import json
from collections import Counter
from datetime import date
from pathlib import Path

from .execution_stress import run as stress_run, publish
from .experiment_aggregation import _monthly
from .regime import PERIOD, RegimeClassifier
from .research_replay import candle_rows
from .warehouse import sha

TRENDS = ("unknown", "bull", "bear", "range")
VOLATILITIES = ("unknown", "low", "normal", "high")
UNKNOWN = ("unknown", "unknown", "unknown")


def observations(rows):
    """Label *close* timestamps using only the candle prefix available then.

    Trend and volatility are separate dimensions, unlike the strategy's
    high-volatility override. Existing strategy decisions are unchanged.
    """
    classifier = RegimeClassifier()
    labels = {}
    for row in rows:
        classifier.update(*row)
        stamp = row[0] + PERIOD
        if len(classifier.ranges) < 60:
            labels[stamp] = UNKNOWN
            continue
        short = sum(list(classifier.ranges)[-20:])
        full = sum(classifier.ranges)
        # The recent/reference mean ratio is 3 * short / full.
        volatility = ("low" if full and 9 * short <= 2 * full else
                      "high" if full and 2 * short > full else "normal")
        closes = list(classifier.closes)
        path = sum(abs(b-a) for a, b in zip(closes, closes[1:]))
        displacement = closes[-1] - closes[0]
        trend = ("bull" if displacement > 0 else "bear") if (
            path and 2*abs(displacement) >= path and
            10*abs(displacement) >= short) else "range"
        prior = labels.get(stamp - PERIOD, UNKNOWN)
        transition = ("unknown" if "unknown" in prior[:2] else
                      "changed" if prior[:2] != (trend, volatility) else "stable")
        labels[stamp] = (trend, volatility, transition)
    return labels


def at_entry(labels, ms):
    # Never use a partially formed candle, nor carry labels across an
    # absent expected close. The boundary itself is available.
    return labels.get(ms - ms % PERIOD, UNKNOWN)


def cohort(points):
    count = len(points)
    net = sum(points)
    wins = sum(x > 0 for x in points)
    gain = sum(x for x in points if x > 0)
    loss = -sum(x for x in points if x < 0)
    balance = peak = drawdown = 0
    for x in points:
        balance += x
        peak = max(peak, balance)
        drawdown = max(drawdown, peak - balance)
    return {
        "closed_trades": count, "wins": wins,
        "realized_points": net, "win_rate": wins / count if count else None,
        "profit_factor": gain / loss if loss else None,
        "expectancy_points": net / count if count else None,
        "filtered_closed_trade_drawdown_points": drawdown,
        "extra_cost_fixed_trades": {str(p): net-p*count for p in (2, 5, 10, 20)},
    }


def attribute(item, labels, first, last):
    # Revalidate trade chronology, point arithmetic, monthly sums and flags.
    points, _ = _monthly(item, first, last)
    trends = {key: [] for key in TRENDS}
    volatilities = {key: [] for key in VOLATILITIES}
    transitions = {key: [] for key in ("unknown", "stable", "changed")}
    joint = {t + "/" + v: [] for t in TRENDS for v in VOLATILITIES}
    assignments = []
    for trade, net in zip(item["result"]["trades"], points):
        trend, vol, transition = at_entry(labels, trade["entry_ms"])
        trends[trend].append(net)
        volatilities[vol].append(net)
        transitions[transition].append(net)
        joint[trend + "/" + vol].append(net)
        assignments.append({"trend": trend, "volatility": vol, "transition": transition})
    return {
        "entry_labels_in_trade_order": assignments,
        "total": cohort(points),
        "open_position_excluded": item["result"]["open_position"],
        "by_trend": {k: cohort(v) for k, v in trends.items()},
        "by_volatility": {k: cohort(v) for k, v in volatilities.items()},
        "by_transition": {k: cohort(v) for k, v in transitions.items()},
        "by_joint_regime": {k: cohort(v) for k, v in joint.items()},
    }


def run(warehouse, candles, month):
    if month.day != 1 or not date(2016, 12, 1) <= month < date(2025, 1, 1):
        raise ValueError("month-aligned development data only")
    last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
    path = candles / "15_mid.csv"
    before = sha(path)
    report = stress_run(warehouse, candles, month)
    if any(item["candle_sha256"] != before for item in report["reports"].values()):
        raise ValueError("candle provenance mismatch")
    labels = observations(candle_rows(path))
    if sha(path) != before:
        raise ValueError("candles changed during attribution")
    attributed = {key: attribute(item, labels, month, last)
                  for key, item in report["reports"].items()}
    # Compare independent stress cohorts; changed fills may change membership.
    for key, result in attributed.items():
        base = attributed[key.split("/")[0] + "/BASE"]
        for dimension in ("by_trend", "by_volatility", "by_transition", "by_joint_regime"):
            for label, metrics in result[dimension].items():
                metrics["delta_realized_points_vs_base"] = (
                    metrics["realized_points"] - base[dimension][label]["realized_points"])
    report["regime_attribution"] = {
        "protocol": "causal_entry_regime_v1",
        "candle_sha256": before,
        "classification": {"warmup_true_ranges": 60, "recent_true_ranges": 20,
                           "low_vol_ratio_max": "2/3", "high_vol_ratio_above": "3/2",
                           "trend_efficiency_min": "1/2", "displacement_min_recent_mean_tr": 2,
                           "zero_reference_volatility": "normal"},
        "observed_candle_close_counts": dict(sorted(Counter(
            t + "/" + v for t, v, _ in labels.values()).items())),
        "candidates": attributed,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, type=date.fromisoformat)
    parser.add_argument("--warehouse-root", type=Path, required=True)
    parser.add_argument("--candle-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    destination = args.output.resolve()
    if destination.exists() or any(root.resolve() in destination.parents
                                   for root in (args.warehouse_root, args.candle_root)):
        parser.error("choose a new output file outside input roots")
    key = args.month.strftime("%Y/%m")
    result = run(args.warehouse_root / key, args.candle_root / key, args.month)
    publish(destination, result)
    print(json.dumps({"month": result["month"],
                      "regime_attribution": "completed",
                      "candidates": len(result["regime_attribution"]["candidates"])}))


if __name__ == "__main__":
    main()
