# AT-R002 Phase 5 — Interrupted synthetic workspace classification

The synthetic workspace has no reopen-for-write API. Recovery provides
read-only namespace inspection of an operator-identified Linux /tmp fixture
workspace and a separately supplied frozen synthetic plan. Plan entries must
match the generated fixture bytes before opening any filesystem object. The
lexical path must have the exact fixture naming pattern. This pattern is not
authentication: an operator must identify the genuine test workspace.

Inspection validates owner-only directory mode, current root identity, and
the existing regular owner-only single-link writer guard. It opens the guard
read-only and attempts nonblocking exclusive flock. It does not create,
replace or unlink the guard. Directory members are observed via descriptor
operations; only metadata of expected artifact names is inspected. No plan,
receipt or fixture payload is opened, read, hashed, copied or parsed.

| Classification | Observed namespace |
| --- | --- |
| UNSTARTED_REVIEW | Only a valid lock is visible; no claim of prior non-use |
| STAGED_REVIEW | Exact stage names and expected metadata; no receipt |
| PREPARED_REVIEW | Stage names and a bounded prepared receipt are visible |
| PUBLISHED_REVIEW | Published directory and prepared receipt are visible |
| BUSY_REVIEW | Cooperating writer currently holds the lock |
| BLOCKED_REVIEW | Invalid, incomplete, aliased, inaccessible or conflicting metadata |

Every classification explicitly denies recovery, research, trading,
custody, provenance, physical-publication qualification and crash durability.
No automatic cleanup, replay, adoption or promotion exists. A correctly sized
tampered artifact can still produce STAGED_REVIEW: this is intentionally a
metadata observation, never content integrity or authorization evidence.
The same PUBLISHED_REVIEW applies to a killed process immediately after
rename and one killed after successful return; the prepared receipt cannot
distinguish them. No persistent completion journal is provided.

Tests actually send SIGKILL to a child process at six boundaries: unstarted,
partial stage, verified stage, prepared before rename, renamed before parent
fsync, and after successful return. Separate-process inspection checks the
resulting namespace, kernel lock release and repeated denial reports. Other
tests cover live lock contention, missing or linked artifacts, unexpected
entries, malformed paths, nonfixture plans and same-size tampering without
payload access. Temporary fixture data is removed only by the test harness
after inspection.

This is process-interruption testing on the test filesystem, not a simulated
power failure or proof of persistence after a machine/filesystem crash.
Same-UID modification, mount substitution and hostile filesystems remain
outside the test trust model. Dataset custody, trusted durable state, actual
host isolation and independent provenance require separate evidence.
