"""Offline adapter for registered generated EURUSD cases. No historical loader."""
from dataclasses import asdict, replace
from datetime import date
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from . import fxpro_continuous as capital, paper_fixture, pullback_scan
from .development_boundary import development_month
from .paper_release_policy import identity
from .pullback_research_protocol import SCENARIOS
from .risk_gate import Policy
from .sizing import decimal_exact

MONTH = date(2021, 2, 1)
# Logical event stream plus both as-of calendar histories, independent of
# Parquet writer version. The latency scenario uses the base quotes.
_BASE = "76e8745f5830584be0907fd4c8e246e967685fda846ceb468a9f8fcaf74e3af8"
PINS = (_BASE, "88fe5c86fc8e0508cfead8306e1d24ce4215e12160af851ad619fe6dce490dbe", _BASE)


def _usd(value):
    return str(decimal_exact(value))


def _summary(rows, tape, scenario, implementation):
    if len(rows) != len(pullback_scan.PATTERNS):
        raise ValueError("incomplete backtest")
    balance = peak = Fraction(capital.INITIAL)
    gross = fees = financing = worst = Fraction(0)
    decisions = []
    cursor = wins = losses = flats = 0
    for row in rows:
        step = row["scan"]
        if (row["tape_sha256"] != tape or row["exit_stress"]["review_required"]
                or row["trading_authorized"] or row["paper_authorized"] or row["retry_authorized"]
                or step["start"] != cursor or step["end"] <= cursor or step["gap"] is not None
                or Fraction(row["equity_usd"]) != balance):
            raise ValueError("inconsistent backtest receipt")
        cursor = step["end"]
        trade = row["trade"]
        if trade is not None:
            pnl = Fraction(trade["units"]) * trade["side"] * (
                trade["exit_points"] - trade["entry_points"]) / 100000
            fee = Fraction(trade["commission_usd"])
            debit = Fraction(trade["financing_debit_usd"])
            net = pnl - fee - debit
            if (row["status"] != "closed" or pnl != Fraction(trade["gross_usd"])
                    or net != Fraction(trade["net_usd"]) or min(fee, debit) < 0):
                raise ValueError("invalid settlement")
            gross += pnl
            fees += fee
            financing += debit
            balance += net
            wins += net > 0
            losses += net < 0
            flats += net == 0
        elif row["status"] != "entry_rejected":
            raise ValueError("unsettled decision")
        peak = max(peak, balance)
        worst = max(worst, peak - balance)
        actual = row["capital"]
        if tuple(Fraction(actual[k]) for k in (
                "balance_usd", "peak_usd", "drawdown_usd", "max_drawdown_usd")) != (
                balance, peak, peak - balance, worst):
            raise ValueError("capital reconciliation failed")
        decisions.append(dict(end=cursor, reason=row["reason"], trade=trade, balance_usd=_usd(balance)))
    cfg = SCENARIOS[scenario]
    return dict(protocol="generated_pullback_summary_v1", month="2021-02", symbol="EURUSD",
                scenario=cfg.name, scenario_sha256=identity(asdict(cfg)),
                policy_sha256=identity(asdict(Policy())), implementation_sha256=implementation,
                logical_tape_sha256=PINS[scenario], decisions=decisions, opening_usd=str(capital.INITIAL),
                closing_usd=_usd(balance), gross_usd=_usd(gross), commission_usd=_usd(fees),
                financing_usd=_usd(financing), net_usd=_usd(balance - capital.INITIAL),
                max_settled_drawdown_usd=_usd(worst), wins=wins, losses=losses, flat=flats,
                rejected=len(rows)-wins-losses-flats, synthetic_only=True,
                historical_authorized=False, dataset_provenance_verified=False,
                research_accepted=False, paper_authorized=False, trading_authorized=False)


def run(*, month, scenario, roots, journal, account_ref, trust, expected_trust_sha256,
        review_plan, retain_receipt):
    """Refuse all but the registered generated month before creating a tape."""
    development_month(month)
    if (month != MONTH or type(scenario) is not int or not 0 <= scenario < len(PINS)
            or type(account_ref) is not capital.CapitalRef or account_ref.scan != "regular"
            or not callable(review_plan) or not callable(retain_receipt)):
        raise ValueError("registered synthetic month and scenario required")
    generated = pullback_scan.replay("regular", scenario)
    if (replace(generated, evidence={}).sha256 != PINS[scenario]
            or generated.evidence["synthetic_only"] is not True
            or generated.evidence["research_accepted"] is not False):
        raise ValueError("unexpected generated data")
    tape = generated.sha256
    engine = paper_fixture._implementation()
    implementation = identity(dict(engine=engine, adapter=sha256(Path(__file__).read_bytes()).hexdigest()))

    def review(plan):
        if plan["tape_sha256"] != tape or plan["implementation_sha256"] != engine:
            raise ValueError("changed plan input")
        return review_plan(plan)

    result = paper_fixture.run_series(
        roots, journal=journal, account_ref=account_ref, scenario=scenario, trust=trust,
        expected_trust_sha256=expected_trust_sha256, review_plan=review, retain_receipt=retain_receipt)
    if result["review_required"] or result["research_accepted"]:
        raise ValueError("backtest requires review")
    summary = _summary(result["receipts"], tape, scenario, implementation)
    return dict(summary=summary, summary_sha256=identity(summary), tape_sha256=tape,
                receipt_sha256=[identity(row) for row in result["receipts"]])
