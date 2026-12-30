# Generated EURUSD backtest adapter

Use pullback_backtest.run with month=date(2021, 2, 1) and scenario 0, 1 or 2.
The date labels one synthetic session in the development interval. It makes
no claim of full monthly coverage. A reserved date, another development month
or an invalid scenario fails before any replay input is requested.

Supply the same fresh account, journal, roots, trust and two review callbacks
as paper_fixture.run_series, with the regular scan profile. The adapter accepts
no historical paths, market payloads, permission flags or alternative loaders.
The temporary disk bridge lives only in the tests. Pending independent custody,
calendar, timezone and governance checks remain outside this exercise.

Run the offline checks from the repository root with the warehouse dependencies.

    REQUIRE_WAREHOUSE=1 PYTHONPATH=tests python -B -m unittest test_pullback_backtest -v

The three scenario indices represent base costs, adverse costs and delayed
execution. A frozen digest covers ordered observations and both synthetic
calendar streams. Base and delay share observations. Each review plan must
also match the full replay digest, including storage evidence, and engine
implementation. The signing and recovery checks remain in the series runner.

Compare summary_sha256 across runs with the same source and scenario. It
covers exact USD amounts, completed decisions, settled drawdown, scenario,
risk policy, implementation and logical observations. It excludes physical
storage metadata and per-run identities. Retain tape_sha256, receipt_sha256
and the original plan and checkpoint pins separately for run-specific audit.
Report hashes detect differences when preserved independently. They do not
authenticate the report or attest source provenance.

Gross P&L uses the simulated entry and exit fills, including slippage. Net
P&L subtracts commission and financing once. Rejected entries count separately
from flat trades. Drawdown uses settled balances only. A stopped, incomplete
or ambiguous series cannot produce a successful summary. Preserve its journal
and claims for review. Never start a new account to retry an interrupted run.

All outcomes are scripted engineering evidence. No historical return or
profitability estimate, research clearance or execution permission follows.
