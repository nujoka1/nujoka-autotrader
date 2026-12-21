# AT-I017: unexpected closing-fill accounting

Scope: synthetic EUR/USD execution fixtures only. No broker authentication,
order transmission, trading permission, or flattening authority is added.

## Defect

At the PR #33 baseline 15d10960403992babe47e8258d2275cfe0630da0,
the reducer rejected a matched close-fill fact in pending, rejected,
open-unprotected, protected, or closed states. The fixture store halted
but did not incorporate those units into its exposure ledger. This can
understate reverse exposure. A close fill is a fact, not an instruction to
close; an unexpected fact must not be discarded.

## Correction

- Retain matching close fills within the existing bounded accounting domain.
- Only a partial fill while already closing retains the closing state.
  All other close fills become unknown and halted.
- Retract local protection claims; account for signed open units without
  clamping reverse exposure to zero.
- Preserve intent matching, idempotent event identity and conflict handling.
- Require gross reconciliation; a nonzero local balance is not flat even
  when an external synthetic inventory says zero.
- Advance the dedicated synthetic fixture schema version from 9 to 10.
  Old fixtures are refused rather than reinterpreted with different reducer
  semantics. No migration or modification of old databases is provided.

## Verification and limits

The added regression initially reported two failures and ten subtest errors
on the baseline. After correction, six regression methods and the selected
81-test local subset passed. The full repository CI is separate evidence.

These tests exercise both directions, lifecycle states, overclose,
duplicate application, conflicting intent identity, receipt-bound chronology,
restart recovery, and refusal of version 9. Persistent reverse-position
reconciliation to an independently authenticated venue remains unimplemented.
Bounded cumulative accounting, real account exposure, execution sequencing,
and the full chronological integration acceptance gate still require
qualification. No production or demo execution authorization is implied.
