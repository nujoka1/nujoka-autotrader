#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
if [[ ! -d .venv ]]; then python3 -m venv .venv; fi
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q autotrader tests
printf '%s\n' 'Offline setup complete. No broker connectivity or trading enabled.'
