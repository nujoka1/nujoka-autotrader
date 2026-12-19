"""Offline synthetic calibration. No evaluation split access in selection."""
import math
from .drift_simulation import PATHS, HORIZON, SCENARIOS, THRESHOLDS, path, manifest_sha256

def first_alarms(values):
    if type(values) is not tuple or len(values)!=HORIZON:
        raise ValueError("complete registered path required")
    alarms={h:None for h in THRESHOLDS}
    score=0.
    for i,z in enumerate(values,1):
        if type(z) not in (int,float) or not math.isfinite(z):
            raise ValueError("invalid standardized return")
        score=max(0.,score-z-.25)
        for h in THRESHOLDS:
            if alarms[h] is None and score>=h:
                alarms[h]=i
    return alarms

def binomial_cdf(k,n,p):
    if type(k) is not int or type(n) is not int or not 1<=n<=PATHS or not 0<=k<=n or not 0<=p<=1:
        raise ValueError("invalid binomial parameters")
    if k==n or p==0:
        return 1.
    if p==1:
        return 0.
    # Sum in log space to avoid underflow in extreme tails.
    lp=math.log(p)
    lq=math.log1p(-p)
    base=math.lgamma(n+1)
    logs=[base-math.lgamma(j+1)-math.lgamma(n-j+1)+j*lp+(n-j)*lq for j in range(k+1)]
    m=max(logs)
    return min(1.,math.exp(m)*math.fsum(math.exp(v-m) for v in logs))

def confidence_bounds(k,n):
    """One-sided 99% Clopper-Pearson bounds, numerically inverted."""
    if type(k) is not int or type(n) is not int or not 1<=n<=PATHS or not 0<=k<=n:
        raise ValueError("invalid sample counts")
    def upper(successes):
        if successes==n:
            return 1.
        lo,hi=0.,1.
        for _ in range(48):
            mid=(lo+hi)/2
            if binomial_cdf(successes,n,mid)>.01:
                lo=mid
            else:
                hi=mid
        return hi
    return max(0.,1-upper(n-k)),upper(k)

def calibrate():
    """Full fixed-size calibration only. No reduced sample acceptance."""
    rows=[]
    for i,scenario in enumerate(SCENARIOS):
        counts={h:0 for h in THRESHOLDS}
        for j in range(PATHS):
            for h,alarm in first_alarms(path("calibration",i,j)).items():
                counts[h]+=alarm is not None
        for h,k in counts.items():
            _,upper=confidence_bounds(k,PATHS)
            rows.append({"scenario":scenario.name,"threshold":h,"alarms":k,
                         "paths":PATHS,"upper_99":upper,"passes":upper<=.05})
    eligible=[h for h in THRESHOLDS if all(r["passes"] for r in rows if r["threshold"]==h)]
    return {"manifest_sha256":manifest_sha256(),"split":"calibration",
            "selected_threshold":min(eligible) if eligible else None,
            "rows":rows,"trading_authorized":False}
