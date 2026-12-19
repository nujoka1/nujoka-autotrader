"""Proposed V2 synthetic research generator; no market inputs."""
import hashlib
import math
import random
from autotrader.drift_simulation import SCENARIOS, PATHS, HORIZON, BURN_IN
from autotrader.drift_reference_v2 import REFERENCE_SIZE

def _rng(split,index,path_index,domain):
    base=(34001 if split=="calibration" else 44001)+index
    seed=hashlib.sha256(f"drift-v2:{base}:{path_index}:{domain}".encode("ascii")).digest()
    return random.Random(int.from_bytes(seed,"big"))

def generate(split,index,path_index,shift=0.,*,transient=False):
    if split not in ("calibration","evaluation"):
        raise ValueError("invalid split")
    if type(index) is not int or not 0<=index<len(SCENARIOS):
        raise ValueError("invalid scenario")
    if type(path_index) is not int or not 0<=path_index<PATHS:
        raise ValueError("invalid path index")
    if type(shift) not in (float,int) or shift not in (0.,.25,.5,1.) or type(transient) is not bool:
        raise ValueError("invalid shift")
    scenario=SCENARIOS[index]
    phi=scenario.phi
    scale=math.sqrt(1-phi*phi)
    def step(x,rng):
        z=rng.gauss(0,1)
        if scenario.heavy_tail:
            z*=math.sqrt(3/(2*rng.gammavariate(2.5,1)))
        return phi*x+scale*z
    rng=_rng(split,index,path_index,"reference")
    x=0.
    for _ in range(BURN_IN if phi else 0):
        x=step(x,rng)
    reference=[]
    for _ in range(REFERENCE_SIZE):
        x=step(x,rng)
        reference.append(x)
    rng=_rng(split,index,path_index,"monitoring")
    monitoring=[]
    for i in range(HORIZON):
        x=step(x,rng)
        monitoring.append(x-shift if i>=50 and (not transient or i<70) else x)
    return tuple(reference),tuple(monitoring)
