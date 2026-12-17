"""AT-019C: read-only, development-only comparison of monthly-reset experiments."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from autotrader.experiment_registry import NAME, _records, digest, sha256
from autotrader.experiments import configs

START = date(2016, 12, 1)
END = date(2025, 1, 1)
EXTRA_COSTS = (2, 5, 10, 20)


def _month(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("expected month YYYY-MM")
    return date.fromisoformat(value + "-01")


def months(first, last):
    """Inclusive, contiguous selection, limited to development months."""
    start, stop = _month(first), _month(last)
    if not START <= start <= stop < END:
        raise ValueError("selection must be within development months 2016-12..2024-12")
    result = []
    while start <= stop:
        result.append(start.strftime("%Y-%m"))
        start = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return result


def _index(root, selected):
    index = json.loads((root / "scheduler-index.json").read_bytes())
    config = index["config"]
    implementation = digest(config["fingerprint"])
    receipts = {}
    for month in selected:
        if month not in index["reports"]:
            raise ValueError("missing scheduler receipt: " + month)
        receipts[month] = digest(index["reports"][month])
    return config, implementation, receipts


def _registry(root, first, last):
    # One short read-only SQL snapshot. Release the database read lock before
    # hashing or parsing reports so a live scheduler is not held up by analysis.
    uri = (root / NAME).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
        conn.execute("PRAGMA query_only=ON")
        rows = conn.execute(
            "SELECT month, candidate, run_id, record FROM runs "
            "WHERE month >= ? AND month <= ? ORDER BY month, candidate",
            (first, last),
        ).fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], []).append(row)
    return grouped


def _month_result(item, month):
    result = item["result"]
    nets = [trade["net_points"] for trade in result["trades"]]
    marked = result["marked_points"]
    realized = result["realized_points"]
    drawdown = result["max_marked_drawdown_points"]
    opened = result["open_position"]
    if (any(type(value) is not int for value in (*nets, marked, realized, drawdown))
            or drawdown < max(0, -marked) or type(opened) is not bool
            or realized != sum(nets) or (not opened and marked != realized)):
        raise ValueError("invalid monthly result accounting: " + month)
    return {
        "month": month,
        "closed_trades": len(nets),
        "winning_trades": sum(value > 0 for value in nets),
        "losing_trades": sum(value < 0 for value in nets),
        "flat_trades": sum(value == 0 for value in nets),
        "winning_trade_points": sum(value for value in nets if value > 0),
        "losing_trade_points": -sum(value for value in nets if value < 0),
        "realized_points": realized,
        "marked_points": marked,
        "monthly_marked_drawdown_points": drawdown,
        "open_position_at_end": opened,
    }


def summarize_months(results):
    if not results:
        raise ValueError("no monthly results")
    if [row["month"] for row in results] != months(results[0]["month"], results[-1]["month"]):
        raise ValueError("noncontiguous monthly results")
    additive = ("closed_trades", "winning_trades", "losing_trades", "flat_trades",
                "winning_trade_points", "losing_trade_points", "realized_points", "marked_points")
    totals = {name: sum(row[name] for row in results) for name in additive}
    n = totals["closed_trades"]
    loss = totals["losing_trade_points"]
    cumulative = peak = month_end_drawdown = 0
    for row in results:
        cumulative += row["marked_points"]
        peak = max(peak, cumulative)
        month_end_drawdown = max(month_end_drawdown, peak - cumulative)
    return {
        **totals,
        "months": len(results),
        "positive_marked_months": sum(row["marked_points"] > 0 for row in results),
        "negative_marked_months": sum(row["marked_points"] < 0 for row in results),
        "flat_marked_months": sum(row["marked_points"] == 0 for row in results),
        "open_month_ends": sum(row["open_position_at_end"] for row in results),
        "win_rate": totals["winning_trades"] / n if n else None,
        "expectancy_points": totals["realized_points"] / n if n else None,
        "profit_factor": totals["winning_trade_points"] / loss if loss else None,
        "profit_factor_status": ("defined" if loss else "no_trades" if not n else "no_losing_trades"),
        "worst_month_marked_drawdown_points": max(
            row["monthly_marked_drawdown_points"] for row in results),
        "month_end_marked_path_drawdown_points": month_end_drawdown,
        "extra_cost_fixed_closed_trades": {
            str(cost): totals["realized_points"] - cost * n for cost in EXTRA_COSTS
        },
    }


def evaluate(root, first, last):
    """Reconcile registry rows against scheduler receipts and report bytes.

    No replay, no mutations, no market/calendar/capital qualification. A selected
    month must already have all five committed receipts. Missing months fail.
    """
    root = Path(root)
    selected = months(first, last)
    before = _index(root, selected)
    _, implementation, receipts = before
    registered = _registry(root, first, last)
    histories = {candidate: [] for candidate in sorted(configs())}
    definitions = {}
    provenance = []

    for month in selected:
        path = root / (month + ".json")
        raw = path.read_bytes()
        expected_sha = receipts[month]
        if sha256(raw) != expected_sha:
            raise ValueError("scheduler report checksum mismatch: " + month)
        # Existing registry verifier reconstructs the exact canonical records
        # (including configuration, result and implementation identities).
        expected = _records(path, month, implementation, expected_sha)
        if registered.get(month) != expected:
            raise ValueError("experiment registry mismatch: " + month)
        report = json.loads(raw)
        shared_dataset = None
        runs = {}
        for _, candidate, run_id, encoded in expected:
            record = json.loads(encoded)
            dataset = record["dataset"]
            if shared_dataset is None:
                shared_dataset = dataset
            elif dataset != shared_dataset:
                raise ValueError("candidate inputs differ: " + month)
            definition = {
                "experiment_id": record["experiment_id"],
                "config_sha256": record["config_sha256"],
                "configuration": record["configuration"],
            }
            if candidate in definitions and definitions[candidate] != definition:
                raise ValueError("experiment definition changed: " + candidate)
            definitions[candidate] = definition
            histories[candidate].append(_month_result(report["reports"][candidate], month))
            runs[candidate] = {"run_id": run_id, "result_sha256": record["result_sha256"]}
        provenance.append({"month": month, "report_sha256": expected_sha,
                           "dataset": shared_dataset, "runs": runs})

    # Unrelated new monthly receipts may arrive during the evaluation.
    # Only the chosen scope and scheduler configuration must remain unchanged.
    if _index(root, selected) != before:
        raise ValueError("selected scheduler provenance changed during evaluation")

    candidates = {
        name: {**definitions[name], "summary": summarize_months(rows), "monthly": rows}
        for name, rows in histories.items()
    }
    baseline = candidates["EXP-002"]["summary"]
    stress = candidates["EXP-002-STRESS"]["summary"]
    return {
        "protocol": "registered_monthly_reset_review_v1",
        "status": "DEVELOPMENT_DESCRIPTIVE_REVIEW_ONLY",
        "validation_stage": "development",
        "symbol": "EURUSD", "timezone": "UTC", "unit": "price_points",
        "first_month": first, "last_month": last, "months": selected,
        "implementation_sha256": implementation,
        "candidates": candidates,
        "cash_benchmark": {"months": len(selected), "closed_trades": 0,
                           "realized_points": 0, "marked_points": 0},
        "paired_stress": {"baseline": "EXP-002", "stress": "EXP-002-STRESS",
                          "realized_points_delta": stress["realized_points"] - baseline["realized_points"],
                          "marked_points_delta": stress["marked_points"] - baseline["marked_points"]},
        "provenance": provenance,
        "research_accepted": False, "calendar_reconciled": False,
        "capital_accounting": False, "out_of_sample": False,
        "limitations": [
            "Local registry and scheduler checksum consistency, not independent source completeness.",
            "Monthly-reset results; open positions are marked, not counted as closed or carried across months.",
            "Profit factor and expectancy pool closed trades, while marked results also include open positions.",
            "Month-end path drawdown is not continuous intramonth or compounded capital drawdown.",
            "Extra cost figures keep existing closed trades fixed; they are not a new execution replay.",
            "Development data only; no strategy selection, capital return, live trading or profitability claim.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="scheduler experiment report root")
    parser.add_argument("--first", required=True, help="first month, YYYY-MM")
    parser.add_argument("--last", required=True, help="last month, YYYY-MM (inclusive)")
    args = parser.parse_args()
    try:
        report = evaluate(args.root, args.first, args.last)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"review refused: {exc}\n")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
