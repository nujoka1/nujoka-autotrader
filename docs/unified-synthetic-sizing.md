# Continuous fixture sizing

Only the generated continuous account opts into joint sizing. The USD 100
rejection fixture, live permissions, account policy and broker grid are unchanged.

The exit overlay increases only the loss per unit. Both assessments use the
same snapshot, grid, fixed costs, margin, remaining daily loss and peak
drawdown limits. Every exit-feasible size must therefore fit entry sizing.
When the exit maximum is smaller, recalculate entry sizing with that lower
unit ceiling. Never prorate the fixed cost. Require the resulting quantity
to match exactly. Reject if either assessment cannot fund the minimum.

The separate exit veto runs before the supervisor review and again before
reservation. Final sizing repeats the calculation and must match the initial
proposal. No automatic resize is permitted during final verification.

## Reproduction

    PYTHONPATH=tests python -B -m unittest test_unified_sizing test_fxpro_exit_stress -v

The grid checks 5 balances, 4 risk fractions, 7 leverage caps and 12 generated
observations per combination. It enumerates broker increments independently.
Of 1,680 decisions, 444 retain their sizes, 324 fit at smaller sizes, 824 fail
entry sizing and 88 fail exit sizing. All 336 USD 100 decisions remain blocked.
The grid resets equity for each observation. These repeated scenarios do not
measure independent trading opportunities, realized returns or profitability.
The alternate policies exist only in tests. The integration test injects a
temporary account snapshot to exercise both reviews at one reduced increment.
