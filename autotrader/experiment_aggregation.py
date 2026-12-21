"""Read-only aggregation of registered independent monthly development replays."""
import argparse
import json
from datetime import date
from pathlib import Path

from .experiment_registry import canonical, digest, register, sha256, guard_registry, validate_receipts, NAME
from .development_boundary import development_range, guard_root, guard_report
from .experiments import configs
from .qdm_bulk import months


def _integer(value):
    if type(value) is not int:
        raise ValueError("noninteger point metric")
    return value


def _monthly(item, first, last):
    result = item["result"]
    start_ms = (first - date(1970, 1, 1)).days * 86400000
    end_ms = ((last - date(1970, 1, 1)).days + 1) * 86400000
    previous = start_ms
    points = []
    for trade in result["trades"]:
        entry, exit = (_integer(trade[k]) for k in ("entry_ms", "exit_ms"))
        side, entry_price, exit_price = (_integer(trade[k]) for k in ("side", "entry", "exit"))
        gross, net = (_integer(trade[k]) for k in ("gross_points", "net_points"))
        if not previous <= entry < exit < end_ms or side not in (-1, 1):
            raise ValueError("trade chronology or side mismatch")
        if min(entry_price, exit_price) <= 0 or gross != side * (exit_price - entry_price):
            raise ValueError("trade price arithmetic mismatch")
        if net != gross - item["costs"]["commission_points"]:
            raise ValueError("trade cost arithmetic mismatch")
        previous = exit
        points.append(net)
    realized = _integer(result["realized_points"])
    marked = _integer(result["marked_points"])
    drawdown = _integer(result["max_marked_drawdown_points"])
    opened = result["open_position"]
    if (type(opened) is not bool or realized != sum(points) or drawdown < 0
            or (not opened and marked != realized)):
        raise ValueError("inconsistent replay totals")
    return points, {
        "month": first.strftime("%Y-%m"),
        "trades": len(points),
        "realized_points": realized,
        "marked_points": marked,
        "monthly_marked_drawdown_points": drawdown,
        "open_position": opened,
    }


def _pooled(rows):
    balance = peak = drawdown = streak = longest = 0
    points = []
    monthly = []
    for trades, observation in rows:
        points.extend(trades)
        for net in trades:
            balance += net
            peak = max(peak, balance)
            drawdown = max(drawdown, peak - balance)
        monthly.append({**observation, "cumulative_closed_trade_points": balance})
        streak = streak + 1 if observation["realized_points"] < 0 else 0
        longest = max(longest, streak)
    gains = sum(x for x in points if x > 0)
    losses = -sum(x for x in points if x < 0)
    wins = sum(x > 0 for x in points)
    count = len(points)
    return {
        "trades": count,
        "wins": wins,
        "losses": sum(x < 0 for x in points),
        "flat_trades": sum(x == 0 for x in points),
        "win_rate": wins / count if count else None,
        "gross_winning_net_points": gains,
        "gross_losing_net_points": losses,
        "realized_points": balance,
        "profit_factor": gains / losses if losses else None,
        "expectancy_points": balance / count if count else None,
        "positive_months": sum(m["realized_points"] > 0 for m in monthly),
        "negative_months": sum(m["realized_points"] < 0 for m in monthly),
        "flat_months": sum(m["realized_points"] == 0 for m in monthly),
        "longest_losing_month_streak": longest,
        "months_with_open_positions": sum(m["open_position"] for m in monthly),
        "max_monthly_marked_drawdown_points": max(m["monthly_marked_drawdown_points"] for m in monthly),
        "stitched_closed_trade_drawdown_points": drawdown,
        "extra_cost_fixed_trades": {str(p): balance - p * count for p in (2, 5, 10, 20)},
        "monthly": monthly,
    }


def aggregate(root, start, end):
    """Require complete month receipts in a single scheduler root, no replay."""
    development_range(start, end)
    intervals = list(months(start, end))
    root = guard_root(root, ("scheduler-index.json",))
    guard_registry(root / NAME)
    index_path = root / "scheduler-index.json"
    snapshot = index_path.read_bytes()
    index = json.loads(snapshot)
    implementation = digest(index["config"]["fingerprint"])
    index_receipts = validate_receipts(index["reports"])
    # Admit the entire requested report set before opening any report payload.
    for first, _ in intervals:
        month = first.strftime("%Y-%m")
        if month not in index_receipts:
            raise ValueError("missing scheduler receipt: " + month)
        guard_report(root, first)
    candidates = {candidate: [] for candidate in sorted(configs())}
    receipts = {}
    for first, last in intervals:
        month = first.strftime("%Y-%m")
        expected = index_receipts[month]
        path = guard_report(root, first)
        # The registry re-derives all five exact records from the report,
        # frozen configurations, expected hash and historical implementation.
        register(path, month, implementation, expected, audit=True)
        data = guard_report(root, first).read_bytes()
        if sha256(data) != expected:
            raise ValueError("report checksum changed: " + month)
        report = json.loads(data)
        items = report["reports"]
        if len({item["candle_sha256"] for item in items.values()}) != 1:
            raise ValueError("candidate candle provenance mismatch: " + month)
        for candidate in candidates:
            candidates[candidate].append(_monthly(items[candidate], first, last))
        receipts[month] = expected
    guard_root(root, ("scheduler-index.json",))
    if index_path.read_bytes() != snapshot:
        raise ValueError("scheduler index changed during aggregation; retry")
    return {
        "schema_version": 1,
        "protocol": "independent_month_aggregation_v1",
        "start": start.isoformat(),
        "end_exclusive": end.isoformat(),
        "months": len(intervals),
        "implementation_sha256": implementation,
        "report_sha256_by_month": receipts,
        "validation_stage": "development",
        "research_accepted": False,
        "calendar_reconciled": False,
        "capital_accounting": False,
        "continuous_replay": False,
        "cash_benchmark": {"realized_points": 0, "drawdown_points": 0},
        "candidates": {key: _pooled(rows) for key, rows in candidates.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="existing registered report root")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True, help="exclusive month boundary")
    args = parser.parse_args()
    print(canonical(aggregate(args.output, args.start, args.end)))


if __name__ == "__main__":
    main()
