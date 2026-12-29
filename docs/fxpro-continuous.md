# Generated EURUSD simulation with USD 2,500 carried between cases

This is an opt-in engineering test. USD 2,500 is a fixed synthetic starting
balance. It is unrelated to the connected demo balance and does not establish
a minimum deposit. There is no broker, history reader, real account input,
release of the persistent halt or order interface. The [USD 100 profile](fxpro-virtual.md)
still rejects every generated case. The existing isolated cases remain
available without a continuous account.

## Reproduce on Linux

    python -B -m unittest discover -s tests -p 'test_fxpro*.py' -v
    python -B -m unittest discover -s tests -p 'test_paper*.py' -v

Each scenario gets its own private temporary account and one two-loss
journal. The test uses two ephemeral fixture keys and a local supervisor
child. These signatures exercise the protocol and confer no independent
approval. The registered tapes are scripted, with one case per distinct UTC
day. Each next day's starting equity and flat free margin equal the previous
close. The peak and drawdown are measured at settlements only. No intratrade
mark-to-market, same-day accumulation or overnight settlement is modeled.

The unchanged sizing policy includes 0.25% per trade, 1% daily loss,
5% drawdown, a 1x internal leverage ceiling and a 50% margin reserve.
The registered stress envelope proposes a size. A second exit stress check
must admit the same size before reservation. Reservation and
settlement use the same modeled round-trip opening commission described in
the USD 100 profile, replacing the hypothetical commission and financing.
Slippage remains in the generated fills. Only first-tier intraday sizes
whose commission fits inside the original allowance are supported.

## Observed generated outcomes

The first two scenes deliberately stop out, one long and one short, each
for 1,000 EUR. All eight remaining scenes per path are refused by the
consecutive-loss latch before a supervisor challenge. No reset is applied.

| Scenario | Final USD | Maximum settled drawdown USD | Losses above original estimate |
| --- | ---: | ---: | ---: |
| Base | 2497.3859993 | 2.6140007 | 2 of 2 |
| Adverse costs | 2497.2059993 | 2.7940007 | 0 of 2 |
| Adverse timing | 2497.1859993 | 2.8140007 | 2 of 2 |

## Exit stress and the original underestimates

The original sizing estimate understated four of six scripted losses. Its
stop-gap assumptions were 20 points for base and delayed execution and 40
for adverse costs. The first executable quote to cross the stop already
exceeded all three assumptions. Higher cost allowances masked the missing
gap in the adverse-cost total. A price point here is 0.00001 USD per EUR.

Both sides gave the same point attribution. The gap is the distance from
the stop to the first crossing bid for a long or ask for a short. Movement
from that quote to the executable mark at exit is signed, so an improvement
reduces the loss. Explicit exit slippage is added once. Settlement still
uses actual generated fills and the opening fee.

| Scenario | First gap | Wait (ms) | Move while waiting | Slippage | Total past stop | Original USD | Revised USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base | 81 | 100 | 0 | 3 | 84 | 0.96 | 1.81 |
| Adverse costs | 83 | 100 | 0 | 6 | 89 | 1.57 | 2.22 |
| Adverse timing | 81 | 400 | 6 | 3 | 90 | 1.00 | 2.00 |

For this generated sensitivity test we chose a round 100-point minimum
first-gap shock and 5 points per started 100 ms of configured exit delay,
with at least one interval. We chose these assumptions after seeing the
fixtures. They are uncalibrated. Coverage on these same six examples is
a regression check and provides no out-of-sample evidence or loss guarantee.

The account genesis and signed plan bind the allowances. Before the probe
and again before reservation, the second calculation replaces the original
gap with max(original gap, 100) plus the drift allowance. All other sizing
inputs stay fixed. If the proposal no longer fits, the simulator rejects
it. No outcome, scene direction or future quote is used in that calculation.
The original estimate remains in trade.stressed_loss_usd for comparison.
The additional decision and its estimate are in exit_stress.entry and
exit_stress.final. No estimate changes the realized debit.

A protective exit settles first. A loss exceeding the revised estimate,
an excessive first gap, adverse movement beyond the drift allowance or
elapsed wait above the configured latency sets exit_stress.review_required.
The ledger acknowledges the settled receipt but refuses the next scene.
Tests perturb only the post-entry quotes to exercise these cases, including
a delayed quote without additional loss. This version requires fresh v2
fixtures. A v1 chain cannot continue under changed assumptions. Preserve
prior evidence separately. Never restart a blocked path with a fresh account.

## Account and interruption protocol

1. Create one clean two-loss journal using the scenario's generated policy
   and a separate empty owner-only account directory. Call
   fxpro_continuous.initialize with that journal and scenario. Keep the
   returned CapitalRef and checkpoint outside the account directory.
2. Keep the same journal open. Use a new private runtime directory per
   scene. Pass equity=2500 and the current account_ref to paper_fixture.provision.
   The amount selects the profile. Sizing reads the carried balance.
   Sign the resulting exact plan and retain its digest. The signed scope
   binds the account chain, loss checkpoint and physical journal storage.
3. Pass the same account_ref to paper_fixture.run. An exclusive scene claim
   precedes the runtime attempt. The chain and pending claim are checked
   again before reservation. A close must account for one reservation and
   one close event. A rejection must leave the entire loss snapshot unchanged.
   The terminal receipt precedes the final account record. Both are synced.
4. Retain the returned receipt digest and its capital_checkpoint. Acknowledge
   the latest receipt with paper_fixture.recover and the original reference.
   To advance, use CapitalRef(root, receipt["capital_checkpoint"]). Replaying
   the account checks the externally retained head, recomputes capital and
   checks the linked loss snapshot against the open journal at admission.

Recovery only acknowledges pinned evidence. It does not certify current
journal health or reopen the journal. A restart hold, unresolved claim,
stale reference, missing outcome or ambiguous write requires review.
Never delete an attempt or recreate an account to resume it. The runtime
and account files and journal are separate writes, without atomic group
commit or automatic reconciliation. The model assumes trusted local
directories, cooperative writers and independent checkpoint retention.
Same-user rollback and power-loss durability remain outside the evidence.
