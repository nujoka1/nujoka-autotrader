"""Independent synthetic evaluation; caller must enforce single-use governance."""
from .drift_simulation import PATHS, SCENARIOS, THRESHOLDS, path, manifest_sha256
from .drift_calibration import first_alarms, confidence_bounds

def summarize(alarms, *, shifted):
    if type(alarms) is not tuple or len(alarms)!=PATHS or type(shifted) is not bool:
        raise ValueError("full registered evaluation required")
    if any(a is not None and (type(a) is not int or not 1<=a<=200) for a in alarms):
        raise ValueError("invalid alarm index")
    count=sum(a is not None for a in alarms)
    if not shifted:
        _,upper=confidence_bounds(count,PATHS)
        return {"alarms":count,"paths":PATHS,"upper_99":upper,"passes":upper<=.05}
    pre=sum(a is not None and a<=50 for a in alarms)
    eligible=PATHS-pre
    delays=tuple(a-50 for a in alarms if a is not None and 51<=a<=100)
    detected=len(delays)
    lower=confidence_bounds(detected,eligible)[0] if eligible else None
    return {"paths":PATHS,"pre_alarms":pre,"eligible":eligible,
            "detected_within_50":detected,"censored_at_50":eligible-detected,
            "conditional_detection":detected/eligible if eligible else None,
            "unconditional_detection":detected/PATHS,"lower_99":lower,
            "mean_detected_delay":sum(delays)/detected if detected else None,
            "restricted_mean_delay":(sum(delays)+50*(eligible-detected))/eligible if eligible else None,
            "passes":lower is not None and lower>=.80}

def evaluate(calibration):
    if type(calibration) is not dict or calibration.get("manifest_sha256")!=manifest_sha256() or calibration.get("split")!="calibration" or calibration.get("trading_authorized") is not False:
        raise ValueError("matching calibration required")
    h=calibration.get("selected_threshold")
    if h is None:
        return {"status":"inconclusive_no_candidate","trading_authorized":False}
    if type(h) is not int or h not in THRESHOLDS:
        raise ValueError("invalid selected threshold")
    rows=[]
    for i,scenario in enumerate(SCENARIOS):
        for shift,transient in ((0.,False),(.5,False),(.25,False),(1.,False),(.5,True)):
            alarms=tuple(first_alarms(path("evaluation",i,j,shift,transient=transient))[h] for j in range(PATHS))
            result=summarize(alarms,shifted=shift!=0.)
            primary=not transient and shift in (0.,.5)
            rows.append({"scenario":scenario.name,"shift":shift,"transient":transient,
                         "primary":primary,"metrics":result})
    passed=all(r["metrics"]["passes"] for r in rows if r["primary"])
    return {"manifest_sha256":manifest_sha256(),"threshold":h,"split":"evaluation",
            "status":"synthetic_gates_passed" if passed else "inconclusive",
            "rows":rows,"trading_authorized":False}
