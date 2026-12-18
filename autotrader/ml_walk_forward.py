"""Purged chronological probability benchmark for proxy labels; never trades."""
import argparse
import json
import math
from datetime import date, datetime, time, timezone
from pathlib import Path

from .execution_stress import publish
from .incremental_scheduler import fingerprint
from .ml_baseline import FEATURES, HORIZON, PERIOD, fit, load, metrics, predict
from .qdm_bulk import months
from .research_replay import millis
from .walk_forward import END, START, folds

PROXY_COST = 20
OPTIMIZER = {"epochs": 50, "lr": .05, "l2": .01}


def boundary(value):
    return millis(datetime.combine(value, time.min, timezone.utc))


def _diagnostics(rows, probabilities):
    result = metrics(rows, probabilities)
    tpr = result["recall"]
    negatives = result["tn"] + result["fp"]
    tnr = result["tn"] / negatives if negatives else None
    result["specificity"] = tnr
    result["balanced_accuracy"] = (tpr+tnr)/2 if tpr is not None and tnr is not None else None
    result["prevalence"] = result["positives"]/result["count"]
    bins = [{"count": 0, "probability_sum": 0.0, "positive_sum": 0} for _ in range(10)]
    for row, p in zip(rows, probabilities):
        bucket = bins[min(9, int(p*10))]
        bucket["count"] += 1
        bucket["probability_sum"] += p
        bucket["positive_sum"] += row.y
    result["calibration_bins"] = [
        {"lower": i/10, "upper": (i+1)/10, "count": b["count"],
         "mean_probability": b["probability_sum"]/b["count"] if b["count"] else None,
         "observed_frequency": b["positive_sum"]/b["count"] if b["count"] else None}
        for i, b in enumerate(bins)]
    return result


def evaluate_samples(rows, start, end, train=24, test=6):
    if not START <= start < end <= END:
        raise ValueError("development data only")
    sequence = [first for first, _ in months(start, end)]
    windows = list(folds(sequence, train, test))
    if not windows:
        raise ValueError("insufficient contiguous development months")
    rows = list(rows)
    previous = boundary(start)-1
    for row in rows:
        if (type(row.available_ms) is not int or type(row.label_end_ms) is not int
                or not previous < row.available_ms < boundary(end)
                or row.available_ms % PERIOD or row.label_end_ms != row.available_ms+HORIZON*PERIOD
                or row.label_end_ms > boundary(end) or type(row.y) is not int
                or row.y not in (0, 1) or len(row.x) != len(FEATURES)
                or not all(math.isfinite(v) for v in row.x)):
            raise ValueError("invalid chronological sample")
        previous = row.available_ms
    if rows and rows[0].available_ms < boundary(start):
        raise ValueError("sample outside development period")

    records, pooled_rows, pooled_model, pooled_constant = [], [], [], []
    for training, testing in windows:
        lo, cut = boundary(training[0]), boundary(testing[0])
        last_index = sequence.index(testing[-1])+1
        stop = boundary(sequence[last_index] if last_index < len(sequence) else end)
        # Strict purge at both boundaries. Labels finishing on a boundary
        # are excluded, even though the last complete candle may be known.
        tr = [r for r in rows if lo <= r.available_ms and r.label_end_ms < cut]
        te = [r for r in rows if cut <= r.available_ms and r.label_end_ms < stop]
        if not te or {r.y for r in tr} != {0, 1}:
            raise ValueError("insufficient fold samples or training classes")
        model = fit(tr, **OPTIMIZER)
        prevalence = sum(r.y for r in tr)/len(tr)
        probabilities = [predict(model, r.x) for r in te]
        constant = [prevalence]*len(te)
        records.append({
            "training_start": str(training[0]), "training_end_exclusive": str(testing[0]),
            "assessment_start": str(testing[0]),
            "assessment_end_exclusive": str(sequence[last_index] if last_index < len(sequence) else end),
            "training_samples": len(tr), "training_positive_fraction": prevalence,
            "purged_training_labels": sum(lo <= r.available_ms < cut <= r.label_end_ms for r in rows),
            "purged_assessment_labels": sum(cut <= r.available_ms < stop <= r.label_end_ms for r in rows),
            "model": model, "assessment": _diagnostics(te, probabilities),
            "constant_prevalence": _diagnostics(te, constant),
            "always_negative": _diagnostics(te, [0.0]*len(te)),
        })
        pooled_rows.extend(te)
        pooled_model.extend(probabilities)
        pooled_constant.extend(constant)
    return {
        "protocol": "purged_proxy_walk_forward_v1", "features": list(FEATURES),
        "start": str(start), "end_exclusive": str(end), "training_months": train,
        "assessment_months": test, "horizon_bars": HORIZON, "proxy_cost_points": PROXY_COST,
        "optimizer": OPTIMIZER, "folds": records,
        "pooled_assessment": _diagnostics(pooled_rows, pooled_model),
        "pooled_constant_prevalence": _diagnostics(pooled_rows, pooled_constant),
        "pooled_always_negative": _diagnostics(pooled_rows, [0.0]*len(pooled_rows)),
        "unused_tail_months": [str(m) for m in sequence[sequence.index(windows[-1][1][-1])+1:]],
        "proxy_only": True, "holdout_executed": False, "trade_execution_evaluated": False,
        "research_accepted": False, "calendar_reconciled": False, "live_trading_authorized": False,
    }


def run(source, start, end, train=24, test=6):
    if not START <= start < end <= END:
        raise ValueError("development data only")
    # Validate windows before reading large input files.
    if not list(folds([a for a, _ in months(start, end)], train, test)):
        raise ValueError("insufficient contiguous development months")
    implementation = fingerprint(True)
    rows, hashes = load(source, start, end, PROXY_COST)
    result = evaluate_samples(rows, start, end, train, test)
    if fingerprint(True) != implementation:
        raise ValueError("implementation changed")
    result.update(implementation_sha256=implementation, inputs=hashes)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.add_argument("--train", type=int, default=24)
    p.add_argument("--test", type=int, default=6)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    output = a.output.resolve()
    if output.exists() or a.source.resolve() in output.parents:
        p.error("choose new output outside source root")
    result = run(a.source, a.start, a.end, a.train, a.test)
    publish(output, result)
    print(json.dumps({"protocol": result["protocol"],
                      "assessed_samples": result["pooled_assessment"]["count"]}))


if __name__ == "__main__":
    main()
