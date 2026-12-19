# AT-I017 chronological synthetic acceptance runner

Status: implementation contract; not acceptance evidence.

## Boundary
Offline synthetic fixtures only. No broker, holdout, dispatch, flatten or release authority.
All outputs explicitly deny trading authorization.

## Required sequence
1. Validate typed fixture inputs, common UTC decision time, source revision and fixture identity.
2. Invoke risk_admission.admit_fixture with actual market, session, calendar, opportunity and risk inputs. Never substitute a fabricated successful ResearchAdmission.
3. Use the existing risk receipt encoder and ExecutionIntent.from_receipt for hypothetical admitted cases. A denied decision must not create an intent.
4. Apply typed execution events in chronological availability order to a fresh FixtureStore. Preserve late fills, duplicates and conflicts. Do not infer fills from intended orders.
5. Apply complete gross reconciliation observations at the current execution checkpoint. Net-only evidence is diagnostic only.
6. Evaluate supervisor health, monitoring continuity and drift qualification using actual component interfaces. Preserve all denials.
7. Record integrated safety diagnostics and validate the journal/snapshot checkpoint. Restart from persistent state and compare replayed exposure and diagnostics.

## Evidence and acceptance
Bind each scenario to a canonical fixture digest, source revision, ordered event identifiers, availability times, observed outcomes and final persistent checkpoints. Caller-provided digests are not independent authentication. Do not read restricted market data.
Required scenarios: denied opportunity, admitted hypothetical intent, partial fill, wrong protection, late fill, overfill, overclose, reverse offset, hedged zero net, stale/incomplete gross inventory, duplicate conflict, missing supervisor, frozen/crossed quote, monitoring breach, unqualified drift, storage failure and restart.
Every scenario must assert expected outcomes and absence of trading/flatten authorization. No skipped required scenarios. Separate mocked fault injection from real storage and process tests. Record actual CI results, not expected counts.
Cross-component atomicity and independent checkpoint custody remain separate requirements. No production acceptance follows from synthetic success.
