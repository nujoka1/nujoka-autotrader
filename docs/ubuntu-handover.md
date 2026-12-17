# Native Ubuntu handover (offline + read-only diagnostic)

Use a separate checkout: mkdir -p ~/Projects ; cd ~/Projects ; gh repo clone nujoka1/nujoka-autotrader ; cd nujoka-autotrader ; bash scripts/setup.sh . If venv is missing, install the Ubuntu package matching the installed Python. Do not change Quant Lab.

First send only the final test summary and any error, not credentials. The optional broker diagnostic requires an approved independent cTrader Open API application and accounts-scope demo authorization; see docs/ctrader-probe.md. Keep credentials local; never send them in chat or GitHub. No funded account needed. SDK handshake remains unverified.

Independent historical import: python -m autotrader.history_cli --csv data/quotes.csv --output reports/import-smoke . CSV schema timestamp,bid,ask with offset-aware timestamps and contiguous minute coverage.

Paper prefix diagnostic: mkdir -p reports ; .venv/bin/python -m autotrader.paper_runtime --journal reports/paper-new.db < quotes.jsonl . Each line is a JSON object with timestamp, bid and ask strings. This is a bounded streaming-input offline benchmark, not a continuous broker subscription or order simulator. It recomputes the prefix (quadratic cost), requires a fresh journal, and does not resume positions or guarantee fills. No synthetic output may be represented as real historical performance.

Outstanding gates: install SDK, authenticate read-only demo, verify instrument details and feed semantics, acquire genuine history, model broker costs and margin, independent out-of-sample evaluation, continuous paper runtime and recovery. No live execution. No modifications to Quant Lab.
