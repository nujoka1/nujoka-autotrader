"""Diagnostic rolling comparator, never a candidate selection mechanism."""
import math
from .drift_simulation import HORIZON, ROLLING_THRESHOLDS, PATHS, SCENARIOS, path
from .drift_evaluation import summarize

def rolling_alarms(values):
    if type(values) is not tuple or len(values)!=HORIZON:
        raise ValueError("complete path required")
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):
        raise ValueError("invalid standardized return")
    alarms={h:None for h in ROLLING_THRESHOLDS}
    for i in range(20,HORIZON+1):
        mean=math.fsum(values[i-20:i])/20
        for h in alarms:
            if alarms[h] is None and mean<=h:
                alarms[h]=i
    return alarms

def diagnostics(split,scenario_index,shift=0.,*,transient=False):
    if split!="calibration" or shift!=0. or transient is not False:
        raise ValueError("comparator restricted to calibration null diagnostics")
    results={h:[] for h in ROLLING_THRESHOLDS}
    for j in range(PATHS):
        for h,a in rolling_alarms(path(split,scenario_index,j)).items():
            results[h].append(a)
    return [{"scenario":SCENARIOS[scenario_index].name,"threshold":h,
             "metrics":summarize(tuple(alarms),shifted=False),
             "diagnostic_only":True,"trading_authorized":False}
            for h,alarms in results.items()]
