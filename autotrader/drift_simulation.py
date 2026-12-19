"""Synthetic calibration inputs; no market data or broker access."""
from dataclasses import dataclass, asdict
import hashlib
import json
import math
import random
import sys

@dataclass(frozen=True)
class Scenario:
    name: str
    phi: float
    heavy_tail: bool

SCENARIOS=(Scenario("gaussian_iid",0.,False),
           Scenario("gaussian_ar03",.3,False),
           Scenario("gaussian_ar06",.6,False),
           Scenario("student5_iid",0.,True),
           Scenario("student5_ar03",.3,True))
PATHS=10000
HORIZON=200
BURN_IN=1000
THRESHOLDS=(4,6,8,10,12)
ROLLING_THRESHOLDS=(-.25,-.5,-.75,-1.)
SHIFTS=(0.,.25,.5,1.)
SPLITS=("calibration","evaluation")

def manifest():
    return {"protocol":"drift_simulation_v1","synthetic_only":True,
            "trading_authorized":False,"python":sys.version,
            "rng":"random.Random MT19937; gauss and gammavariate",
            "scenarios":[asdict(s) for s in SCENARIOS],
            "paths":PATHS,"horizon":HORIZON,"burn_in":BURN_IN,
            "thresholds":THRESHOLDS,"rolling_thresholds":ROLLING_THRESHOLDS,
            "shifts":SHIFTS,"shift_start":51,"transient_end":70,
            "seed_mapping":"14001+i calibration; 24001+i evaluation; SHA256 domain-separated per path",
            "allowance":.25,"confidence":"one-sided exact binomial 99% per scenario",
            "null_upper_limit":.05,"detection_lower_limit":.80}

def manifest_sha256():
    return hashlib.sha256(json.dumps(manifest(),sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def path(split, scenario_index, path_index, shift=0., *, transient=False):
    if split not in SPLITS or type(scenario_index) is not int or not 0<=scenario_index<len(SCENARIOS):
        raise ValueError("invalid simulation scenario")
    if type(path_index) is not int or not 0<=path_index<PATHS:
        raise ValueError("invalid path index")
    if type(shift) not in (int,float) or shift not in SHIFTS or type(transient) is not bool:
        raise ValueError("unregistered shift")
    base=(14001 if split=="calibration" else 24001)+scenario_index
    seed=int.from_bytes(hashlib.sha256(f"drift-v1:{base}:{path_index}".encode()).digest(),"big")
    rng=random.Random(seed)
    scenario=SCENARIOS[scenario_index]
    scale=math.sqrt(1-scenario.phi**2)
    x=0.
    result=[]
    for i in range(-BURN_IN if scenario.phi else 0,HORIZON):
        innovation=rng.gauss(0.,1.)
        if scenario.heavy_tail:
            innovation*=math.sqrt(3./(2*rng.gammavariate(2.5,1.)))
        x=scenario.phi*x+scale*innovation
        if i>=0:
            active=i>=50 and (not transient or i<70)
            result.append(x-shift if active else x)
    return tuple(result)
