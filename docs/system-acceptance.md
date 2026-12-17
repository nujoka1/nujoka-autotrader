# AT-018A system acceptance protocol

Dedicated dependency-required warehouse CI on Python 3.11 and 3.14. Synthetic fixture exercises QDM CSV validation, Parquet conversion, 21 candle outputs, causal strategy replay, independent capital-aware shadow runtime and persistent halt; tests corruption rejection. Only the disk reserve check is mocked for hosted CI. These tests are not historical evidence, performance benchmarks or trading approval.

Release blockers: real monthly source-count/timezone and calendar reconciliation; full decade acquisition; local PyArrow runtime; real end-to-end replay; continuous capital accounting including financing and margin; walk-forward economic results and untouched prospective evaluation; crash injection and multiprocess stress; authenticated local read-only broker adapter and dedicated demo account; sustained paper runtime and watchdog; execution disabled. No automatic release or order submission.

Local first-month acceptance commands (after acquisition partition completed, in repository venv):
python -m pip install -r requirements-warehouse.txt
python -m autotrader.warehouse --confirm-utc --start 2016-12-01 --end 2017-01-01
python -m autotrader.candle_store --start 2016-12-01 --end 2017-01-01
python -m autotrader.research_replay --month 2016-12 --output reports/replay-2016-12-v1.json

Do not run another QDM process while bulk acquisition is active. No changes to acquisition module. Local archive remains private. Quant Lab untouched.
