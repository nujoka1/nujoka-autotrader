"""Synthetic research estimators; not qualified operational references."""
from dataclasses import dataclass
import math

REFERENCE_SIZE=500
PHI_LIMIT=.8

@dataclass(frozen=True)
class ReferenceEstimate:
    mean: float
    marginal_scale: float
    phi: float
    long_run_scale: float
    residual_scale: float
    last: float

    def __post_init__(self):
        fields=(self.mean,self.marginal_scale,self.phi,self.long_run_scale,self.residual_scale,self.last)
        if any(type(x) not in (int,float) or abs(x)>1e13 or not math.isfinite(x) for x in fields):
            raise ValueError("invalid reference parameters")
        if abs(self.phi)>PHI_LIMIT or min(self.marginal_scale,self.long_run_scale,self.residual_scale)<=0:
            raise ValueError("invalid reference scale or dependence")
        expected=self.marginal_scale*math.sqrt((1+self.phi)/(1-self.phi))
        if not math.isclose(self.long_run_scale,expected,rel_tol=1e-12,abs_tol=0):
            raise ValueError("inconsistent long-run scale")

    @property
    def trading_authorized(self):
        return False

def estimate(values):
    """Population marginal variance; centered lag-one OLS without intercept.

    Residual scale is RMS of 499 residuals using the clipped coefficient.
    All quantities are fitted exclusively on the 500 reference observations.
    """
    if type(values) is not tuple or len(values)!=REFERENCE_SIZE:
        raise ValueError("exactly 500 reference observations required")
    if any(type(x) not in (float,int) or abs(x)>1e12 or not math.isfinite(x) for x in values):
        raise ValueError("invalid reference value")
    mean=math.fsum(values)/REFERENCE_SIZE
    centered=tuple(x-mean for x in values)
    variance=math.fsum(x*x for x in centered)/REFERENCE_SIZE
    denominator=math.fsum(x*x for x in centered[:-1])
    if variance<=0 or denominator<=0:
        raise ValueError("degenerate reference")
    phi=max(-PHI_LIMIT,min(PHI_LIMIT,math.fsum(a*b for a,b in zip(centered[:-1],centered[1:]))/denominator))
    marginal=math.sqrt(variance)
    long_run=marginal*math.sqrt((1+phi)/(1-phi))
    residual=math.sqrt(math.fsum((b-phi*a)**2 for a,b in zip(centered[:-1],centered[1:]))/(REFERENCE_SIZE-1))
    if not all(math.isfinite(s) and s>0 for s in (marginal,long_run,residual)):
        raise ValueError("invalid scale")
    return ReferenceEstimate(mean,marginal,phi,long_run,residual,float(values[-1]))

def standardize(reference,values,family):
    """Apply frozen parameters; no updates or fitting on monitoring values."""
    if type(reference) is not ReferenceEstimate or family not in ("A","B"):
        raise ValueError("invalid reference or family")
    if type(values) is not tuple or len(values)!=200:
        raise ValueError("complete monitoring path required")
    if any(type(x) not in (float,int) or abs(x)>1e12 or not math.isfinite(x) for x in values):
        raise ValueError("invalid monitoring value")
    if family=="A":
        result=tuple((x-reference.mean)/reference.long_run_scale for x in values)
    else:
        previous=(reference.last,)+values[:-1]
        result=tuple(((x-reference.mean)-reference.phi*(p-reference.mean))/reference.residual_scale for p,x in zip(previous,values))
    if not all(math.isfinite(x) for x in result):
        raise ValueError("invalid standardized path")
    return result
