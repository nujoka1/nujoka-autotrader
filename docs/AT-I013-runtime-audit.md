# Runtime audit

Reviewed service_watchdog.py, processing_lock.py and risk_gate.py at AT-I013 base, plus the AT-I012 fixture store design.

- Historical Watchdog is a daemon thread in the monitored process. Its progress timestamp is worker-reported; systemd notifications are not an independent trading admission interlock. Preserve it for historical acquisition.
- processing_lock.lock provides cooperative Linux flock on a persistent inode and rejects legacy markers. Reuse its protocol for a dedicated supervisor ownership path, not the acquisition lock.
- risk_gate.assess is pure and accepts caller-supplied account/quote timestamps and flags. Its default 2000 ms quote/account age is stricter than the proposed 3000 ms supervisor quote threshold. Both must apply; never relax the risk gate.
- AT-I012 fixture store owns its database for its lifetime. Do not give the supervisor a second writer to that database. Use separate durable supervisor state and a fail-closed admission composition. Historical confirmed-flat is not current exposure evidence.
- Local elapsed deadlines require monotonic clock and boot identity; UTC quote age requires a separate clock. Neither proves broker clock accuracy.
- A worker must check supervisor health before each hypothetical admission; a stale or missing supervisor record denies admission. Persistent halt cannot be cleared by a heartbeat.

## Design boundary

Independent process, dedicated ownership path, bounded typed heartbeat observations, separate persistent interlock. No broker adapter, dispatch, or changes to acquisition service. A later integration test must demonstrate actual worker denial after supervisor death; pure assessment alone is insufficient.
