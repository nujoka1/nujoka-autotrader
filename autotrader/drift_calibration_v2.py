"""Synthetic V2 calibration only; execution requires frozen protocol."""
from itertools import product
from autotrader.drift_simulation import SCENARIOS, PATHS
from autotrader.drift_simulation_v2 import generate
from autotrader.drift_reference_v2 import estimate, standardize
from autotrader.drift_evaluation import summarize

FAMILIES=("A","B")
ALLOWANCES=(.25,.5)
THRESHOLDS=(4,6,8,10,12,16,20)
CANDIDATES=tuple(product(FAMILIES,ALLOWANCES,THRESHOLDS))

def alarms(values,allowance):
    score=0.
    result=dict.fromkeys(THRESHOLDS)
    for i,z in enumerate(values,1):
        score=max(0.,score-z-allowance)
        for h in THRESHOLDS:
            if result[h] is None and score>=h:
                result[h]=i
        if result[THRESHOLDS[-1]] is not None:
            break
    return result

def calibrate():
    rows=[]
    invalid=[]
    for index,scenario in enumerate(SCENARIOS):
        for shift in (0.,.5):
            samples={c:[] for c in CANDIDATES}
            failures=0
            for j in range(PATHS):
                ref,mon=generate("calibration",index,j,shift)
                try:
                    fitted=estimate(ref)
                    transformed={f:standardize(fitted,mon,f) for f in FAMILIES}
                except (ValueError,OverflowError,ZeroDivisionError):
                    failures+=1
                    continue
                for f,k in product(FAMILIES,ALLOWANCES):
                    for h,first in alarms(transformed[f],k).items():
                        samples[f,k,h].append(first)
            if failures:
                invalid.append({"scenario":scenario.name,"shift":shift,"invalid_paths":failures})
                continue
            for c in CANDIDATES:
                rows.append({"scenario":scenario.name,"shift":shift,"candidate":list(c),"metrics":summarize(tuple(samples[c]),shifted=bool(shift))})
    eligible=[c for c in CANDIDATES if not invalid and sum(r["candidate"]==list(c) and r["metrics"]["passes"] for r in rows)==2*len(SCENARIOS)]
    return {"protocol":"drift_v2_proposed","split":"calibration","rows":rows,"invalid":invalid,"selected_candidate":list(eligible[0]) if eligible else None,"trading_authorized":False}
