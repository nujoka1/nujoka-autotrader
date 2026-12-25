# AT-M010 — Frozen candidate acceptance (synthetic only)

Status: offline fixture contract implemented; no real candidate selected,
no promotion, no holdout access and no paper/demo/live authorization.
Dependent on M008 and optional M009. Real candidate review also depends
on R002–R013 as applicable, particularly independent trial admission and
R013 authorization. The M009 negative fixture deltas are not reversed
by this work.

## Contract

`autotrader/pullback_acceptance.py::assess_fixture` accepts only bounded,
plain synthetic JSON-shaped values. It checks a canonical SHA-256 seal,
including a single candidate's market, confirmation, exit, loss and
context modes; policy, implementation, trial-registration, development
data, calendar, cost, benchmark and exact fixture criteria fingerprints.
The development interval cannot cross the exclusive 2025-01-01 boundary.
No historical loader or broker dependency is imported.

1. Before evaluation, the proposer and reviewer sign domain-separated
   freeze claims that bind the seal and trust policy. Verify distinct
   test principal identities, distinct Ed25519 public keys, roles,
   revocation and validity. An external retained trust hash and exact
   freeze-envelope hash must match.
2. Check chronology: freeze precedes run; run finishes before review;
   every evidence item is created after completion and by review time.
   The freeze must have been valid at run start.
3. Require exactly one evidence item per required category, with strict
   boolean assertions and seal-bound canonical artifact hashes:
   governance, trial, data, cost/capital, statistics, runtime safety and
   reproducibility; additionally context for the M009 variant.
4. Reconcile all three statistical scenario receipts (base, adverse
   costs, adverse timing); exact rational totals, non-overlapping
   year-local folds with an intervening gap, trade counts, lower bounds,
   family-adjusted p-values, drawdown, unresolved exposure and benchmark
   deltas. A context fixture additionally requires the paired delta to
   equal the benchmark delta and be positive in every scenario.
5. After evaluation, both test principals sign a separate claim binding
   the exact packet, freeze envelope, seal and trust policy. Verify
   within an explicit caller-supplied UTC validity window (at most 24h).
6. Return immutable diagnostics. Even `fixture_criteria_met` has
   `research_accepted = trading_authorized = holdout_authorized =
   paper_authorized = False` and `selected_candidate = None`.
   No registry updates, order calls, service actions or promotion.

The v1 fixture criteria hash is
`753c68116958f355d9e846bbe135673194bc2a1ec65525063d6df2cfaec3f3b3`.
Fixed **test-only** criteria exercise at least 20 trades, three folds
and two years; a 5R drawdown bound, adjusted p at most 1/20, positive
net/lower bound/every fold and benchmark delta across all scenarios,
no unresolved exposure. These are mechanical test values, not a
recommendation or approval for EURUSD or a real account. No real
acceptance thresholds were chosen from any market data. A real protocol
must be independently justified and frozen before a registered trial,
with a sample-size/power rationale, costs, capital limits and credible
economic and multiple-testing criteria.

## Tests and limitations

`tests/test_pullback_acceptance.py::AcceptanceTests` uses ephemeral
Ed25519 keys and generated receipts. It covers canonical binding,
external checkpoints, wrong/missing/revoked signatures, expired/future
review, chronology, restricted interval, invalid artifacts, exact
arithmetic, stress losses, insufficient sample, excessive drawdown,
unresolved exposure, benchmark and context failures, incompatible
M008/M009 report shapes, unavailable verifier, bounded plain-value
snapshots and mutation during signature verification. Verify with:

```
python -B -m unittest discover -s tests -p 'test_pullback_acceptance.py' -q
```

Signature verification uses the OS OpenSSL Ed25519 executable,
no shell, bounded subprocess timeout, temporary public verification
material only. Missing verification support fails closed. Test keys
are generated at runtime and never committed.

**Critical open limitations:** signed assertions are not independent
proof of the truth of the underlying artifacts; code/data/config/cost
identities in the seal are declared receipt hashes, not self-measured
attestations. The fixture trust and checkpoint pins, claimed chronology
and UTC clock are caller supplied. It is a read-only evaluator of a
snapshot, not an independently secured approval store, timestamp service
or universal replay-prevention mechanism. Do not integrate this fixture
contract into a decision/dispatch path. R003 signed trial and atomic
approval work lives on a separate draft series; there is no claimed
integration. Real qualification, custody, exact reproducible full-history
cost-adjusted evidence (including power and selection-bias assessment),
runtime checks and release approval remain outstanding. No actual
history, acquisition, running services, Quant Lab or broker was touched;
existing research receipts and protected tests are unchanged.

Next safe independent track: AT-P001 delegated-trading threat model and
mandate for MT5-first/MT4 eventual support, offline only. No terminal or
broker connection as part of that ticket.
