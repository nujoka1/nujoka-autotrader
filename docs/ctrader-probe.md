# Read-only demo SDK probe (AT-006)

Optional official SDK: install ctrader-open-api in the project's isolated virtual environment only. Dependency versions and native Ubuntu SDK installation have not yet been verified. Do not install globally.

Register an independent application at https://openapi.ctrader.com/ and obtain read-only accounts-scope authorization using the official authentication guide: https://help.ctrader.com/open-api/account-authentication/ . Keep credentials local; never commit them or send them in chat. Do not reuse Quant Lab credentials.

The probe expects local environment variables CTRADER_CLIENT_ID, CTRADER_CLIENT_SECRET, CTRADER_ACCESS_TOKEN and CTRADER_DEMO_ACCOUNT_ID. Run .venv/bin/python -m autotrader.broker_probe --output instrument.json with a fresh output path. The diagnostic connects only to the demo endpoint, validates the account against the authorized list, and requests symbol metadata. No order messages, no token refresh, no trading. Raw volume fields are protocol units (hundredths of a unit); do not infer account sizing from them without verifying broker conditions.

Historical retrieval is still pending. Official tick responses contain separate bid/ask histories and newest-first timestamp deltas; truncated responses require explicit handling. Do not fabricate paired quotes or treat trend bars as executable bid/ask data. See https://help.ctrader.com/open-api/symbol-data/ and https://help.ctrader.com/open-api/messages/ .

Mock tests exercise validation helpers only, not the network handshake. Probe has not been authenticated or executed against the broker. Continuous paper runtime and actual historical evaluation remain outstanding.
