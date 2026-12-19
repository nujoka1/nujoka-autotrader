"""Frozen calibration-only protocol metadata; no operational authority."""
import hashlib
import json
import sys
from pathlib import Path
from dataclasses import asdict
from autotrader.drift_simulation import SCENARIOS, PATHS, HORIZON, BURN_IN
from autotrader.drift_reference_v2 import REFERENCE_SIZE, PHI_LIMIT
from autotrader.drift_calibration_v2 import CANDIDATES

SOURCE_FILES=("drift_protocol_v2.py","drift_calibration_v2.py","drift_reference_v2.py","drift_simulation_v2.py","drift_simulation.py","drift_evaluation.py","drift_calibration.py")

def manifest():
    root=Path(__file__).resolve().parent
    return {"protocol":"drift_v2_calibration_1","synthetic_only":True,
            "trading_authorized":False,"split":"calibration",
            "python":sys.version,"rng":"random.Random MT19937 gauss/gammavariate",
            "source_sha256":{name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in SOURCE_FILES},
            "scenarios":[asdict(s) for s in SCENARIOS],"paths":PATHS,
            "reference_size":REFERENCE_SIZE,"horizon":HORIZON,"burn_in":BURN_IN,
            "phi_limit":PHI_LIMIT,"estimator":"population variance; centered lag-one OLS clipped; residual RMS",
            "seed_namespace":"drift-v2","calibration_base":34001,"evaluation_base":44001,
            "domains":["reference","monitoring"],"continuous_ar_state":True,
            "candidates":[list(c) for c in CANDIDATES],"shifts":[0.,.5],
            "shift_start":51,"detection_end":100,"confidence":.99,
            "max_false_alarm_upper":.05,"min_detection_lower":.8,
            "invalid_path_policy":"any invalid path blocks selection",
            "selection":"first eligible in listed candidate order",
            "evaluation_enabled":False,"comparator":"deferred diagnostic only"}

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def manifest_sha256():
    return hashlib.sha256(encode(manifest())).hexdigest()
