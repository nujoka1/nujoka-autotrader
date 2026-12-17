# Read-only state and local recovery foundations

Partial bid/ask assembly uses a two-second maximum inter-side timestamp age by default. This is not wall-clock freshness: a future network adapter must measure receipt age, clock skew, session identity and reconnects. Reset clears state; no network adapter is implemented. Same-timestamp updates are permitted in assembly but downstream strict replay still rejects duplicate snapshots.

The SQLite diagnostic journal supports durable transactions, ordered cursor reads and idempotent event IDs across restarts. It is not tamper-proof or a broker execution ledger. Do not store credentials, tokens or private account details in payloads. No automatic process restart or broker reconciliation is implemented.

Native Ubuntu offline installation: bash scripts/setup.sh . Requires Python 3.11+ and working venv module. No global installation. No paid APIs. The historical workflow is manual-only after repeated rate limiting. No authentic historical results. SDK adapter, authenticated history retrieval and live connection remain pending. No changes to Quant Lab.
