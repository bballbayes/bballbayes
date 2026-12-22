# BBallBayes system state

**2026-12-22 UTC · S07.P04.** Local subject `S07.P04: Reconcile asynchronous monthly balances and resume verified upward stops`, based on `9eb8535`. [Evidence](completed.md#s07p04--asynchronous-monthly-quota-accounting)

| Area | Current state |
| --- | --- |
| Deployment | The installed monthly service remains at `f1218d6`. It stopped at 17:55:49 UTC on December 21 after 85 starts, 41 captures and 43 empties. The 81,843 pending queries include the interrupted schedule window. The original incident remains latched. |
| Diagnosis | The owner supplied a verified HTTP 200 receipt with an upward balance discrepancy of eight calls. The local arithmetic check stopped acquisition. The private response body was not retained for that request. |
| Correction | DATA-07 now records valid asynchronous readings and keeps the lower capacity estimate without refunding attempts. The 500,000-call shared subscription, 400,000-attempt project ceiling, 100,000 historical allocation, commitments and current reserve remain independent constraints. |
| Verification | 29 focused tests and 260 full regression tests passed without skips. A disposable upgrade preserved the original evidence and resumed at the missing request. |
| Isolation | DATA-02 remains in force. Only ending years 2017–2025 are in scope. No production changes, authenticated requests, protected data reads, separate 2027 work or synchronization. |

**Next action.** The owner can run the [update and resumption command](README.md#s07p04-monthly-historical-downloader) with the reviewed ledger attempt ID while the original monthly allocation is active. Live service behavior remains unverified.
