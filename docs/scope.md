# AT-000: Foundation

Target: native Ubuntu, independent repository, no mandatory paid AI API. Initial market candidate EUR/USD. Broker integration candidate cTrader Open API, subject to official documentation and demo verification. Python chosen for portable headless research; C# cBot integration may be considered separately.

## Boundaries

- No changes to Quant Lab, shared credentials or datasets.
- Simulation only. No live broker endpoints or wallet integrations.
- No martingale, loss-chasing or guaranteed return assumptions.
- No AI-generated orders or self-modifying risk limits.
- All monetary calculations must account for costs, currency conversion and broker volume constraints before execution integration.

## Acceptance gates

1. Unit tests and deterministic replay.
2. Historical out-of-sample evaluation with realistic costs and no look-ahead.
3. Broker demo integration and restart/reconciliation testing.
4. Forward observation and independent review. Software correctness is not evidence of a profitable strategy.

## Status

Foundation only. No market data, broker connectivity, strategy performance or deployment verified. Keep real capital outside the system.
