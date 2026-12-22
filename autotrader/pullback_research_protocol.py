"""AT-M008: frozen synthetic-only comparison specification.

No registry approval is implied by a manifest digest. Independent historical
research admission and trial custody remain separate requirements.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal as D
from hashlib import sha256

from .calendar_qualification import canonical
from .pullback_execution import Candidate, Timing, EXIT_MODES
from .stressed_sizing import CostEnvelope

PROTOCOL = "pullback_comparative_fixture_v1"
PRIMARY = Candidate("london_or_ny_normal_high","close_break",EXIT_MODES[0])
EQUITY_USD = D("10000")  # fixed isolated fixture, not a proposed trading account
KEY = b"at-m008-generated-fixture-verifier-only"


@dataclass(frozen=True)
class Variant:
    name: str
    candidate: Candidate | None
    loss_mode: str | None


VARIANTS = (
    Variant("cash",None,None),
    Variant("primary",PRIMARY,"count_only"),
    Variant("overlap",Candidate("london_ny_overlap_normal_high","close_break",EXIT_MODES[0]),"count_only"),
    Variant("high_only",Candidate("london_or_ny_high_only","close_break",EXIT_MODES[0]),"count_only"),
    Variant("activity_range",Candidate(PRIMARY.market,"close_break_activity_range",EXIT_MODES[0]),"count_only"),
    Variant("momentum_exit",Candidate(PRIMARY.market,PRIMARY.confirmation,EXIT_MODES[1]),"count_only"),
    Variant("two_loss_latch",PRIMARY,"two_loss_latch"),
)


@dataclass(frozen=True)
class Scenario:
    name: str
    costs: CostEnvelope
    timing: Timing
    extra_quote_spread_points: int


SCENARIOS = (
    Scenario("base",CostEnvelope(2,3,8,2,4,5,20,D(".10"),D(".05")),Timing(100,100,5000),0),
    Scenario("adverse_costs",CostEnvelope(4,6,16,4,8,10,40,D(".20"),D(".10")),Timing(100,100,5000),4),
    Scenario("adverse_timing",CostEnvelope(2,3,8,2,4,5,20,D(".10"),D(".05")),Timing(400,400,5000),0),
)


@dataclass(frozen=True)
class Scene:
    day: str
    hour: int
    side: int
    path: str
    news: str = "clear"
    high_volatility: bool = False
    strong_confirmation: bool = True


# Deliberately scripted, not sampled markets or economic release dates.
# Chronological history carries journal state across the partition boundary.
SCENES = (
    Scene("2016-12-13",13,1,"stop"),
    Scene("2017-01-17",13,-1,"stop"),
    Scene("2018-01-16",13,1,"target",high_volatility=True),
    Scene("2019-01-15",13,1,"target",strong_confirmation=False),
    Scene("2020-01-14",13,1,"stop",news="blocked"),
    Scene("2021-01-19",9,1,"target"),
    Scene("2022-01-18",13,-1,"stop",high_volatility=True),
    Scene("2023-01-17",13,1,"target",news="missing"),
    Scene("2024-01-16",13,1,"target"),
    Scene("2024-01-23",13,1,"momentum"),
)
SPLITS = (("development_fixture","2016-12-01","2021-01-01"),
          ("validation_fixture","2021-01-01","2025-01-01"))


def plain(value):
    """Canonical JSON values; never silently coerce floating point."""
    if type(value) is D:
        return str(value)
    if type(value) is dict:
        return {k:plain(v) for k,v in value.items()}
    if type(value) in (tuple,list):
        return [plain(v) for v in value]
    return value


def identity(value):
    return sha256(canonical(plain(value))).hexdigest()


def specification():
    return plain({
        "protocol":PROTOCOL,"synthetic_only":True,"symbol":"EURUSD","account_currency":"USD",
        "variants":[asdict(v) for v in VARIANTS],
        "scenarios":[asdict(s) for s in SCENARIOS],
        "scenes":[asdict(s) for s in SCENES],"splits":SPLITS,
        "candidate_budget":len(VARIANTS),"matrix_cells":len(VARIANTS)*len(SCENARIOS),
        "account":{"equity":EQUITY_USD,"minimum_units":"1000","step_units":"1000",
                   "maximum_units":"10000","margin_rate":"1","fixed_isolated_equity":True},
        "no_reset":True,"carry_state_across_splits":True,
        "risk_r_denominator":"initial entry-to-stop USD price risk, excludes costs",
        "drawdown":"realized additive P&L only; starts at zero per group; no intratrade MTM",
        "year_and_regime_attribution":"scene date and causal formation-time market classification",
        "rejection":"unresolved exposure, journal fault or incomplete matrix invalidates comparison",
        "selection":"none; all cells retained, cash zero, zero trades expectancy null",
        "source":"generated deterministic nonhistorical fixture; no external loader",
        "fixture_semantics":"price drift exposes latency; momentum case has subsequent adverse M5 close",
        "stress_scope":"adverse costs rerun quote spread, slippage/debits and sizing; adverse timing reruns both latencies",
        "risk_envelope_scope":"incremental stress components are sizing assumptions, not automatically realized charges",
    })
