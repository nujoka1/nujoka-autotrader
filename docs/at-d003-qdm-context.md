# AT-D003 — Supplemental QDM context acquisition

This draft uses the existing monthly QDM tick validation/publication routine with explicit symbol identity. It adds an isolated acquisition entry point, not an additional research or trading engine.

## Scope

- Initial approved symbols: GBPUSD, USDJPY, USDCHF, XAUUSD, AUDUSD, USDCAD. The operator's QDM instrument definitions include Dukascopy definitions for these six; registration and provider availability are separate.
- Development-only observation range: December 2016 through December 2024 inclusive. Explicit month-aligned half-open bounds are required. No supplemental 2025+ export is requested.
- Only individual registered symbols are updated/exported. QDM must identify each requested symbol as Dukascopy and TICK. QDM 126.3239 reports a newly registered empty symbol with blank timezone and zero days/records. Only that exact empty state may precede the update; populated symbols must report UTC without DST, and the empty symbol must report UTC without DST after its first update and before export. This is configuration evidence, not proof of the underlying timestamp or session calendar.
- Store monthly CSVs and manifests in `<project>/data/context/raw/dukascopy/<symbol>/YYYY/MM`. Do not point the primary warehouse or research service at this directory.
- The established EURUSD manifest schema and CLI defaults remain unchanged. The supplemental wrapper coordinates with the primary current acquisition lock, rejects symlink paths and retains the 100 GiB disk reserve. Do not run another QDM instance or legacy acquisition process concurrently.
- Supplemental manifests identify symbol, declared source and timeframe; raw files are hashed and checked by the existing structural validator. A validated month is still `structural_only`, not qualified or admitted for research.
- QDM's internal provider cache and actual availability are not verified by these offline tests. CLI registration and date-limited update/export need real-pilot verification. No assumption of full tick coverage is made.

## First pilot

From the existing QDM installation register **GBPUSD** if it is not already registered:

    ./qdmcli -symbol action=add symbols=GBPUSD datasource=dukascopy datatype=TICK

From a checkout of this draft (not the running research service):

    python -B -m autotrader.qdm_context --project-root "$HOME/Projects/nujoka-autotrader" --symbols GBPUSD --start 2016-12-01 --end 2017-01-01

Expected result is a structural-only manifest (or verified reuse) for one month in the isolated context directory. An unavailable instrument, wrong registry identity, partial partition, validation failure, lock conflict or inadequate disk space must stop the run. Do not advance to bulk acquisition until the pilot is inspected. More symbols and lower-resolution export formats can be evaluated separately; this draft deliberately uses the existing proven tick CSV format.

## Offline tests

`tests/test_qdm_context.py` checks allowed scopes, registry identity, symlink rejection, lock and path routing, export identity, revalidation/reuse and legacy manifest compatibility. Existing QDM tests remain intact. No API keys, brokers, live orders or real historical files used.
