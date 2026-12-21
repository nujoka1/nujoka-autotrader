# AT-R005 — Fresh independent supervisor challenge (offline)

Base: AT-I017 chronology/rejection recovery, PR #35, f6f4227b9408c252aed656023f72c02fdc3b6c9d.
This is a stacked draft, not an update to main or an operational deployment.

## Problem and design

The existing health publication can remain fresh for several seconds after
its writer exits. Existing v1 worker assessment is deny-only, so this is not
a demonstrated current live-order bypass. A future admission boundary must
not treat a cached health publication as proof that the monitor still runs.

The new Linux-only SupervisorChannel owns an explicitly spawned bounded
monitor process, connected by an inherited private Unix sequence-packet
socketpair. The existing monitor's no-channel interface is preserved. The
child independently checks worker progress, monotonic and UTC consistency,
quote age and the durable halt state periodically even without client requests.
Each challenge is a new random 32-byte nonce. The reply is sampled after the
request, matches the nonce, has bounded canonical encoding, requires same
boot and clock interval, and retains the permanent halt and no-authorization
flags. The client checks child exit before and after the exchange. Missing,
stalled, dead, malformed or replayed replies retire the channel; no automatic
reconnection or rearm. A busy check fails closed. Closing the owner reaps
only its own synthetic monitor. The existing thresholds in supervisor_health,
supervisor_policy and risk_gate are unchanged. The diagnostic round-trip
timeout is new: 1000 ms by default, bounded at 2000 ms, monotonic deadline.

assess_worker_channel in supervisor_interlock is a new deny-only entry preview.
It requires a fresh challenge rather than a cached publication, samples local
UTC after the response, rejects mismatched candidate time, and calls the existing
risk gate with original quote/account timestamps and the post-challenge time.
A healthy monitor and otherwise eligible risk decision still return denial
because the durable halt cannot be released. All faults also deny. No execution
callback, credentials, broker SDK, flatten action or live order implementation
is introduced.

## Verification

New tests/test_supervisor_channel.py (18 methods):
- independent real child, fresh repeated replies and exclusive monitor ownership;
- killed child with a still-fresh health publication, SIGSTOP timeout, retired
  connection and no automatic rearm;
- frozen worker without requests, independent fault persistence, missing halt;
- bounded packets, wrong nonce, stale/future sample, forged flags,
  contradictory health, EOF, invalid timeout, busy channel and path alias;
- eligible risk still denied and stale quote/account / future decision context
  rejected with real host clock, no use of cached publication on death.

Local: all 18 new tests and 36 existing health, process, persistence, policy and
worker tests passed (54 total). Full required CI pending at publication.
No old tests, risk limits, market data, acquisition or running service changed.

## Scope limitations

Socket possession is only a cooperative process-origin check; this is not
authentication against same-UID code, root, compromised child or malicious
local storage. The worker can still fabricate its feed progress, UTC, quote or
account data; account provenance and terminal identity are unqualified. Linux
local filesystem and clock behaviour, including suspend and storage stalls,
require deployment-specific proof. A reply cannot guarantee liveness during
a later network operation; an actual broker dispatch boundary would require
separately reviewed authorization, reconciliation, IPC custody and atomicity.
Existing shadow_runtime and legacy offline simulators are not wired to the
new entry preview, preserving their historical semantics. No broker or live
dispatch path is certified. This is tested on explicitly synthetic fixture
directories only. Do not point the monitor at running services.
