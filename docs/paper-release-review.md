# AT-R009/R012 — Synthetic paper release review contract

This increment freezes the conditions for review of one generated synthetic
paper case. It does not clear a supervisor halt, open a simulated position,
authorize paper/demo/live operation, or add a broker adapter. It is deliberately
stacked over the consolidated validation candidate, not merged into it.

The current deny-only supervisor and persistent pullback runtime remain
unchanged. The separate paper_fixture module consumes eligibility for a
generated hypothetical round trip only. It cannot rearm the supervisor.

## Conditions

- Explicit synthetic-paper-only plan: fixture case ID; runtime, candidate,
  tape, implementation, default risk policy, loss snapshot and fixture trust
  SHA-256 identities. Match external plan and trust pins and exact case scope.
- Two actual Ed25519 signatures, distinct test proposer and reviewer
  principal/key material, dedicated signing domain, no revoked signers.
  Use bounded canonical JSON bytes; no private keys in the evaluator.
- Fixture plan window at most 60 seconds; observation at or after issue,
  no more than 2 seconds old on both clocks; same boot; no rollback, future
  timestamp or excessive clock disagreement. These are fixture bounds.
- An affirmative persistent halt and explicit absence of any prior attempt.
  Missing, malformed or ambiguous state blocks; health alone is insufficient.
- Typed supervisor reply is reachable/healthy and reports persistent halt.
- Typed gross-flat recovery says reconciliation is unnecessary; unknown,
  contradictory or net-only evidence must remain blocked.
- Exact loss-journal snapshot bound to the plan, no reservation, no restart
  hold, no consecutive-loss latch; require two-loss-latch mode and streak
  below the existing limit. No reset of the journal is performed.
- Clear news result with two distinct artifact IDs and no event IDs.
- Re-run the existing default risk gate on a *counterfactual copy* of the
  halted snapshot, evaluated at the review clock. Use unchanged default
  policy. Failed freshness, account/flatness, spread, daily loss, drawdown,
  margin or sizing checks deny. The actual input stays halted.

A passing result is fixture_review_eligible_halted. All results have
paper_authorized, trading_authorized and retry_authorized false.
This is NOT a release receipt. The caller can repeat a pure review;
no replay protection is claimed from a plan hash or prior_attempt flag.
Existing strategy selection/market suitability, confirmation, calendar,
loss accounting, fill and protective-exit checks must remain independent.

## Generated one-shot integration

The policy alone accepts caller-supplied observations. The paper_fixture
runner constructs them from one generated tape, the strategy's actual
pending news check, account, quote, stressed sizing and owned journal.
It has no external market stream or order adapter. Run the integration tests
from the repository root on Linux with OpenSSL available:

    python -B -m unittest discover -s tests -p 'test_paper_fixture.py' -v

Provision an empty private runtime directory and a fresh, separate two-loss
fixture journal. The caller retains the returned plan digest and trust digest
outside the store. Two ephemeral fixture signers sign the exact plan. Both
keys in the tests belong to the test harness. They establish no independent
human approval. The runner checks the signed plan, source file hashes,
runtime and journal identities and record chain. An exclusive attempt
directory and synced begin record precede strategy replay. One attempt per
intact root, including on rejection or interruption. Recreating a store is
outside this guarantee. Never delete a claim to retry.

Gross flatness is scoped to this newly created simulation. It has a single
position slot, no external orders, no pending exit, and a verified genesis
journal with no reservations or closes. No recovered account or external
ledger can enter this path. The fixture starts with USD 100 or USD 10000,
1,000 minimum units and the unchanged default limits. It has no continuous
capital model. A fresh local child is challenged at the proposed entry.
The child's role ends after checking the pre-fill decision and reservation.
It is not a continuous watchdog. The halt stays set. Generated quote and
account ages are preserved relative to host observation time for review.
The original event clock still governs strategy, news and protective exits.
A second stressed sizing check must agree before the journal reservation.

A completed receipt requires verified terminal accounting and no unresolved
reservation. Retain its digest separately. Recovery acknowledges exact pinned
receipt bytes and halt evidence only. It cannot resume, reconcile an external
position, certify the current journal, or release any permissions. Missing
pins or interrupted writes require review. The fixture assumes trusted local
code, ancestors and cooperative storage. Source hashes do not attest loaded
code. Same-user rollback, malicious replacement, crash durability under power
loss, historical performance and real account suitability remain unverified.
