"""Auditable offline logistic baseline. Proxy labels, not executable returns."""
import argparse
import json
import math
import re
from collections import deque
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from .research_replay import candle_rows,millis
from .qdm_bulk import months
from .warehouse import sha
from .development_boundary import development_range, guard_paths, check_manifest_month, guard_root, guard_new_report
from datetime import datetime,timezone,timedelta

PERIOD=900000
HORIZON=4
FEATURES=("return_1","return_4","return_20","mean_range_20","efficiency_20")
@dataclass(frozen=True)
class Sample:
    available_ms:int
    label_end_ms:int
    x:tuple
    y:int

def samples(rows,cost_points=20):
    if type(cost_points) is not int or cost_points<0:
        raise ValueError("invalid proxy cost")
    past=deque(maxlen=21)
    pending=deque()
    previous=None
    for t,o,h,l,c,n in rows:
        if any(type(v) is not int for v in (t,o,h,l,c,n)) or t%PERIOD or not 0<l<=min(o,c)<=max(o,c)<=h or n<=0:
            raise ValueError("invalid candle")
        if previous is not None:
            if t<=previous:
                raise ValueError("nonincreasing candle")
            if t!=previous+PERIOD:
                past.clear()
                pending.clear()
        previous=t
        available=t+PERIOD
        if pending and pending[0][0]==available:
            end,origin,price,x=pending.popleft()
            yield Sample(origin,end,x,int(c-price>2*cost_points))
        past.append((h,l,c))
        if len(past)==21:
            p=list(past)
            path=sum(abs(b[2]-a[2]) for a,b in zip(p,p[1:]))
            x=((c/p[-2][2]-1)*10000,(c/p[-5][2]-1)*10000,(c/p[0][2]-1)*10000,
               sum(hh-ll for hh,ll,_ in p[1:])/20/c*10000,
               (c-p[0][2])/path if path else 0.0)
            pending.append((available+HORIZON*PERIOD,available,c,x))

def sigmoid(x):
    if x>=0:
        return 1/(1+math.exp(-x))
    z=math.exp(x)
    return z/(1+z)

def fit(rows,epochs=100,lr=.05,l2=.01):
    if not rows or {r.y for r in rows}!={0,1}:
        raise ValueError("both classes required")
    if not 1<=epochs<=1000 or not 0<lr<=1 or not 0<=l2<=1:
        raise ValueError("invalid optimizer")
    d=len(FEATURES)
    if any(len(r.x)!=d or not all(math.isfinite(v) for v in r.x) for r in rows):
        raise ValueError("invalid features")
    mean=[sum(r.x[i] for r in rows)/len(rows) for i in range(d)]
    scale=[math.sqrt(sum((r.x[i]-mean[i])**2 for r in rows)/len(rows)) or 1 for i in range(d)]
    z=[tuple((v-m)/s for v,m,s in zip(r.x,mean,scale)) for r in rows]
    w=[0.0]*d
    bias=0.0
    for _ in range(epochs):
        grad=[0.0]*d
        gb=0.0
        for x,r in zip(z,rows):
            e=sigmoid(bias+sum(a*b for a,b in zip(w,x)))-r.y
            gb+=e
            for i,v in enumerate(x):
                grad[i]+=e*v
        bias-=lr*gb/len(rows)
        w=[v-lr*(g/len(rows)+l2*v) for v,g in zip(w,grad)]
    return {"mean":mean,"scale":scale,"weights":w,"bias":bias,"epochs":epochs,"learning_rate":lr,"l2":l2}

def predict(model,x):
    return sigmoid(model["bias"]+sum(w*(v-m)/s for w,v,m,s in zip(model["weights"],x,model["mean"],model["scale"])))

def metrics(rows,probabilities):
    if not rows or len(rows)!=len(probabilities):
        raise ValueError("invalid evaluation")
    tp=fp=tn=fn=0
    loss=brier=0.0
    for r,p in zip(rows,probabilities):
        if not 0<=p<=1:
            raise ValueError("invalid probability")
        q=min(1-1e-15,max(1e-15,p))
        loss-=r.y*math.log(q)+(1-r.y)*math.log(1-q)
        brier+=(p-r.y)**2
        tp+=int(p>=.5 and r.y==1)
        fp+=int(p>=.5 and r.y==0)
        tn+=int(p<.5 and r.y==0)
        fn+=int(p<.5 and r.y==1)
    return {"count":len(rows),"positives":tp+fn,"tp":tp,"fp":fp,"tn":tn,"fn":fn,
            "precision":tp/(tp+fp) if tp+fp else None,"recall":tp/(tp+fn) if tp+fn else None,
            "log_loss":loss/len(rows),"brier":brier/len(rows),"accuracy":(tp+tn)/len(rows)}

def partition(rows,cutoff):
    return ([r for r in rows if r.label_end_ms<cutoff],
            [r for r in rows if r.available_ms>=cutoff])

def experiment(rows,cutoff):
    train,test=partition(rows,cutoff)
    model=fit(train)
    prevalence=sum(r.y for r in train)/len(train)
    return {"features":list(FEATURES),"model":model,"training_samples":len(train),
            "test":metrics(test,[predict(model,r.x) for r in test]),
            "constant_prevalence":metrics(test,[prevalence]*len(test)),
            "always_negative":metrics(test,[0.0]*len(test)),
            "proxy_only":True,"research_accepted":False,"trade_execution_evaluated":False}

def load(root,start,end,cost):
    development_range(start,end)
    if type(cost) is not int or cost < 0:
        raise ValueError("invalid proxy cost")
    root=guard_root(root)
    intervals=list(months(start,end))
    # Phase 1: all partition paths; phase 2: all manifests; phase 3: prices.
    for first,_ in intervals:
        folder=root/first.strftime("%Y/%m")
        guard_paths(folder,first,("manifest.json","15_mid.csv"))
        if not all((folder/name).is_file() for name in ("manifest.json","15_mid.csv")):
            raise ValueError("missing completed candle partition")
    admitted=[]
    for first,last in intervals:
        key=first.strftime("%Y/%m")
        folder=root/key
        guard_paths(folder,first,("manifest.json","15_mid.csv"))
        snapshot=(folder/"manifest.json").read_text()
        m=json.loads(snapshot)
        check_manifest_month(m,first)
        outputs=m.get("outputs")
        expected=outputs.get("15_mid.csv") if isinstance(outputs,dict) else None
        if (type(m.get("price_scale")) is not int or m["price_scale"]!=200000
                or not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected)):
            raise ValueError("candle provenance mismatch")
        admitted.append((first,last,key,folder,snapshot,expected))
    fingerprints={}
    rows=[]
    for first,last,key,folder,snapshot,expected in admitted:
        guard_paths(folder,first,("manifest.json","15_mid.csv"))
        path=folder/"15_mid.csv"
        if (folder/"manifest.json").read_text()!=snapshot or sha(path)!=expected:
            raise ValueError("candle provenance mismatch")
        lo=millis(datetime.combine(first,datetime.min.time(),timezone.utc))
        hi=millis(datetime.combine(last+timedelta(days=1),datetime.min.time(),timezone.utc))
        def bounded():
            for row in candle_rows(path):
                if not lo<=row[0]<hi:
                    raise ValueError("candle outside partition")
                yield row
        rows.extend(samples(bounded(),cost))
        guard_paths(folder,first,("manifest.json","15_mid.csv"))
        if sha(path)!=expected or (folder/"manifest.json").read_text()!=snapshot:
            raise ValueError("input changed")
        fingerprints[key]=expected
    return rows,fingerprints

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--cutoff",type=date.fromisoformat,default=date(2020,1,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2025,1,1))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        development_range(a.start,a.end)
        if not a.start<a.cutoff<a.end or a.cutoff.day!=1:
            raise ValueError("development period only, month-aligned cutoff")
        output=guard_new_report(a.output)
    except (ValueError, FileExistsError) as exc:
        p.error(str(exc))
    rows,hashes=load(Path("data/candles/EURUSD"),a.start,a.end,20)
    result=experiment(rows,millis(datetime.combine(a.cutoff,datetime.min.time(),timezone.utc)))
    result.update(start=str(a.start),cutoff=str(a.cutoff),end_exclusive=str(a.end),horizon_bars=HORIZON,proxy_cost_points=20,inputs=hashes,calendar_reconciled=False)
    output=guard_new_report(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x") as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write("\n")
if __name__=="__main__":
    main()

