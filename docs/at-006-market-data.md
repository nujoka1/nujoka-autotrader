# Read-only market data boundary

AT-006 prototype is an offline normalization interface, not a connected SDK adapter. SpotSnapshot uses normalized complete snapshots with integer 1e-5 prices and Unix millisecond timestamps, matching the intended cTrader spot event mapping. Real events can omit individual quote sides; a future read-only adapter must handle that explicitly, avoid mixing stale sides, validate account/symbol mapping and disconnect recovery. Equal timestamps currently rejected; real feed semantics must be established before changing this policy.

Official references: https://help.ctrader.com/open-api/ and https://github.com/spotware/OpenApiPy .

No SDK installed or authenticated, no credentials stored, no trading endpoints, no order methods, no Quant Lab dependencies. Mock tests cover conversion and fail-closed rejection. The historical provider still returns HTTP 429 after bounded retries, so no genuine historical result is available. CSV import now normalizes offset-aware timestamps to UTC before minute aggregation. Actual paper-account execution, financing, gap risk and broker margin remain unverified.
