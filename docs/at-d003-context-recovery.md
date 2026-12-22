# AT-D003D — Offline interrupted publication recovery

Recover one supplemental monthly partition without QDM, but only when a
previously written temporary validation manifest matches a complete CSV.
Default is a read-only diagnostic. Explicit --apply takes the existing
cooperative acquisition lock exclusively and publishes the validated bytes.

    python -B -m autotrader.qdm_context_recovery --project-root "$HOME/Projects/nujoka-autotrader" --symbol USDJPY --month 2021-10-01

If and only if the diagnostic reports recoverable_structural_only, re-run the
same command with --apply. Both invocations independently revalidate the
entire CSV. No license verification, QDM process, provider request, or cache
change is performed. It works for a staged single symbol-named CSV with
manifest.json.part and for a final ticks.csv with manifest.json.part. A final
published pair is revalidated and left untouched. No temporary manifest means
no staged recovery, even if a raw CSV exists. A malformed or contradictory
manifest, mismatched content, path symlink, ambiguous staged files or active
acquisition stops the operation before publication.

The previous writer's two-rename protocol is retained with fsync of files and
directories and a separately replayable intermediate state. An injected failure
between renames is covered by tests. Unexpected failures during publication may
leave an intermediate state; rerun the diagnostic rather than deleting files.
The operation never overwrites an existing publication under cooperative
locking. Uncoordinated external writers and physical power-loss durability
remain outside this proof. No existing manifest is fabricated or repaired.

A completed QDM update log does not establish cache validity after restart.
This tool intentionally does not skip a future QDM update when no validated
export is recoverable. The user's October 2021 staging was previously empty;
recovery for that particular partition is not expected unless new evidence
exists. No change to the primary EURUSD acquisition, Quant Lab, timestamp
qualification, research admission or trading authorization.
