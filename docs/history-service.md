# AT-018H continuous local processing service

Foreground long-running supervisor intended for subsequent systemd integration. Polls completed monthly manifests through the existing bounded coordinator. One newly published month per batch; processes backlog immediately, waits 60 seconds when idle. Exclusive service lock, atomic service-health.json, stdout state events, bounded exponential retry for lock contention (five consecutive failures), integrity and other unexpected errors fail closed. SIGINT/SIGTERM request shutdown at batch boundary; no guarantee of immediate termination while a stage is running. Heartbeat represents stage/event progress, not a periodic liveness guarantee during long stages. Completed immutable reports serve as checkpoints. Existing reports are revalidated by coordinator on each scan, potentially expensive for large archives. No automatic stale-lock removal, no watchdog or systemd install yet, no broker/QDM control. Hard crash may require manual lock inspection. Service does not run unless locally launched. Tests synthetic; no sustained service acceptance yet.

After real candle and replay parity acceptance:
python -m autotrader.history_service --confirm-utc --output reports/service-processing-v1

Optional --experiment uses development data only and a separate output root. No concurrent standalone warehouse/candle writers. Do not start before parity checks. Next: safe Linux lock recovery, supervisor/watchdog, fault-injection validation. Hosted warehouse workflow failure remains unresolved.
