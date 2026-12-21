# BBallBayes system state

**Verified 2026-12-21 UTC.** Local checkpoint subject `S07.P04: Diagnose historical validation and prepare bounded recovery`, based on `375a2a6`. [Incident report](docs/CBBD_HISTORICAL_VALIDATION.md) · [Verification history](completed.md)

| Area | Current state |
| --- | --- |
| Batch 1 | Stopped at historical-validation. The operator reported five starts, one verified probe, three captures, a failed fourth data sentinel, no unresolved starts or outstanding reservations and successful ledger integrity. Production was untouched. |
| Diagnosis | The installed validator rejects two sides from a postponed game in the reconstructed March 4 UTC window. Its finals-only lookup also rejects other historical box responses. Attempt 493's exact bytes and cause remain unverified. |
| Offline correction | The original plan, 1,449 data queries, 17 sentinels and 52,756 finals remain fixed. A separate private positive schedule requires owner review. Scoped schema failures can be quarantined with immutable receipts. All 227 offline tests passed. No deployment or external synchronization. |
| Recovery gate | DATA-06 applies. Preserve the original application and approval, ledger, lock, captures and failure. The proposed successor verifies the old five starts and limits the exception to the failed slot. At most 1,995 of 2,000 starts remain. Quota, storage, reserve, incident disposition and approval gates still apply. |
| Other work | S07.P03 canary acceptance stands. Persistent 2027 operation is pending. D-04 and DATA-02 remain in force. No holdout access, data qualification, fitting or live requests. |

**Next action.** Independently review the offline checkpoint and supplementary schedule before considering a separately authorized offline installation. Keep the incident open.
