# Generated EUR/USD compatibility with a USD 100 account

This profile answers whether the existing policy can fund FxPro's minimum
size. No connection, historical feed, external balance, account identifier,
credentials or order API is used. Existing isolated cases still work without
an account reference. They cannot continue a signed virtual plan.

## Reproduce

Run on Linux with Python and OpenSSL from the repository root.

    python -B -m unittest discover -s tests -p 'test_fxpro_virtual.py' -v
    python -B -m unittest discover -s tests -p 'test_paper*.py' -v

The three-path test creates a separate temporary USD 100 account per stress
scenario. Each account processes ten ordered generated scenes. The harness
uses two ephemeral test signers. No independent approval is implied.

For persistent runs use fxpro_virtual.initialize on a new private directory
with a fixed scenario index, keeping the returned AccountRef externally.
Supply that reference to paper_fixture.provision and run with equity 100
and a separate fresh journal and runtime for each scene. The signed scope
includes the prior account checkpoint, profile hash and directory identity.
Retain the plan and receipt digests. Acknowledge the latest receipt using
recover with the original reference. Advance to AccountRef(root,
receipt["virtual_checkpoint"]) only after a verified successful return.
The next scene checks the chain from genesis. Missing, changed, duplicate
or incomplete records block the path. An interruption requires review.
Never erase a claim or start another account to resume a path.

## Assumptions and calculations

The FxPro demo EURUSD panel observed 2026-12-29 showed 100,000 EUR per lot,
0.01 to 500 lots, first-tier leverage 1:10,000 and commission of USD 35 per
million per side. The 1,000 EUR increment comes from the [published symbol
terms](https://www.fxpro.com/trading/forex/eurusd). No stop-out threshold
is inferred from the panel's 0% display. Only the minimum is evaluated.
The [FxPro FAQ](https://www.fxpro.com/help-section/faq) describes charging
both sides at opening. We convert EUR to USD at the assumed generated entry
fill. Broker rounding and actual deal charges remain unverified.

The independent estimate combines mark-to-stop, observed synthetic spread,
both scripted slippages, opening round-trip commission and the scenario's
additional stress. It excludes the older fixture's hypothetical fee and
financing instead of adding both models together. Each receipt also reports
the original fixture estimate used by the unchanged sizing gate. Broker
margin uses the generated ask divided by first-tier leverage times units.
Internal required margin still observes the stricter 1x ceiling. Usable
margin keeps the existing fixed-cost and 50% reserve deductions.

Generated entries and exits are intraday away from rollover. The separate
swap calculator takes explicit weekday events and applies the snapshot of
-0.89 long / +0.19 short pips with Wednesday triple. Swap rates change.
No historical swap schedule or broker calendar is inferred.

Only a confirmed rejection can advance this profile. No simulated settlement,
profit credit, compounding or position recovery is implemented. A positive
size would require review and currently fails closed. The account persists
unchanged balance, checkpoint and rejection history. Real trading suitability
and strategy profitability cannot be inferred. The storage model assumes
cooperative local writers, retained pins and trusted directories. It does
not defend against same-user rollback, or attest power-loss durability.
