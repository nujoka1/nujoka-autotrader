# AT-D002C/D — FRED/ALFRED qualification batch

Use a dedicated private output directory outside the repository and tick
warehouse. The existing acquisition pilot HTTP client provides bounded
transport retries and credential redaction. No broker or research code is
executed. All query observation and vintage dates are bounded to 2015–2024.
Date-only vintages are not verified release timestamps; neither licensing,
source vintage completeness nor intraday feature eligibility is established.

Run with the locally configured FRED_API_KEY (never pass it on the command
line or put it into a repository). From a reviewed checkout:

    python -m unittest discover -s tests -p 'test_macro*.py' -v
    python -m autotrader.macro_batch --mode pilot --root "$HOME/Projects/nujoka-autotrader-macro-data"

The pilot requests January–March 2017 for FEDFUNDS, ECBDFR and CPIAUCSL.
Review the actual provider response and qualification manifests before:

    python -m autotrader.macro_batch --mode full --root "$HOME/Projects/nujoka-autotrader-macro-data"

Full mode requires validated FEDFUNDS and CPIAUCSL pilot bundles and an accounted-for ECBDFR outcome; the exact provider-confirmed ALFRED availability failure may be recorded as a gap. It fetches all 20
registered series for 2015–2024. Both modes use a shared local flock, reject
alias output paths and nonprivate output directories, verify existing
artifacts before reuse, and publish exclusive JSON bundles and a final
acquisition manifest. A failed/interrupted series starts again at offset zero;
complete validated artifacts are not downloaded again. Preserve integrity
errors for review instead of overwriting or deleting them. The lock inode
remains on disk; the kernel releases its lock when the process exits.

The artifacts preserve normalized provider observation strings and real-time
validity intervals, checksums, query and counts; they are not raw HTTP
responses or independent proofs of provenance. The provider may clip
intervals, revise historical records, or omit vintages. There is no Parquet
normalization or time-of-day feature join yet. No market data from 2025+
may be requested. Local file integrity is not an independent OS holdout seal.


## Provider-confirmed ALFRED unavailable series

The real ECBDFR pilot returned HTTP 400 explicitly stating that the series
does not exist in ALFRED. The collector recognizes only this exact provider
message for the first page of a historical observations request. It never
follows the provider suggestion to use today's data. Other HTTP 400 errors,
partial download failures and invalid responses still terminate the batch.
A confirmed gap is persisted as a separate immutable
`<series>.unavailable.json` marker; it is not an observation data bundle.
The batch manifest distinguishes requested, acquired, unavailable and
accounted-for counts. `all_series_acquired` is false if any gap exists.
A later alternative-source acquisition requires separate qualification and
must not overwrite this evidence. Prior completed JSON bundles remain valid.
