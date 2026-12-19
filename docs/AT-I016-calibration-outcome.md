# AT-I016 calibration outcome

Status: inconclusive_no_candidate. Trading authorization: false.

Evidence: GitHub Actions run 50445510775, job 155651522255, source branch revision 08247a6e7406887f14fb63d15096152eb643e9d1 (workflow checkout revision retained in artifact).
Artifact: https://github.com/nujoka1/nujoka-autotrader/actions/runs/50445510775/artifacts/17292586173
Artifact ZIP SHA256 reported by upload action: 74d7da5d654c549ec999fd099c6d7c0a7ee74b0f2484c11bfefe09eb44b1bdf0
Manifest SHA256: cc01196c825ab460831705bae30f137150643ef338b6ae034a706110e0462c46

Observed alarm counts per 10000 paths, thresholds 4,6,8,10,12:
- gaussian_iid: 9343,5537,2313,862,308
- gaussian_ar03: 9917,8793,6453,4043,2394
- gaussian_ar06: 9990,9761,9051,7903,6581
- student5_iid: 9159,5490,2452,942,367
- student5_ar03: 9871,8658,6285,4121,2534

Only IID scenarios at h=12 meet the upper one-sided 99% bound <=0.05.
No selected threshold. Independent evaluation not executed by this workflow.
Do not promote this detector, relax the gate, or reuse the evaluation split to tune a replacement. A new protocol and fresh seeds are required for a successor experiment. Existing halted fixture functionality is not evidence of statistical qualification.

Regression evidence at the calibration branch revision: 574 tests passed on Python 3.11 and 3.14 warehouse jobs; offline 565 passed and 9 skipped.
Remaining: reference qualification, comparator diagnostics, crash recovery, independently retained checkpoint and experiment governance. No market or broker evidence established.
