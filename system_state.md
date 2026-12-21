# BBallBayes system state

**Verified 2026-12-21 UTC.** Checkpoint subject `S07.P04: Verify Parquet and prepare historical deployment`, based on implementation `50f88f1506b4e1d057c65c5bd6aa89abd0f2fca7`. [Completion history](completed.md) · [Historical batch runbook](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md)

| Area | Current state |
| --- | --- |
| S07.P03 production | Owner accepted the completed 2027 canary after the read-only production audit. Recovery used 17 cumulative starts, nine renewed requests, five original captures and one offline-revalidated response. The owner verified approval archival and service inactivity at acceptance. |
| Production prerequisites | The original 471 ledger records, original lock inode, verified backup, legacy dispatcher fence and private credential installation were accepted. Production remains on the reviewed renewal software. No deployment or operational ledger modification was part of S07.P04 offline work. |
| Historical acquisition | The engine verifies a frozen positive development inventory and acquires under the existing lock, quota lease and fence without schema migration. The prepared disabled batch has 1,449 data queries, 17 automatic sentinels and 2,000 total possible starts, including account observations, safe splits and bounded retries. Post-expiry renewal uses the archived authorization chain and original cap, including across billing months. |
| Current-season capacity | Historical reservations leave 7,224 attempts and shared metered calls available for separately approved current-season work, in addition to outside commitments. Persistent operation still requires its distinct owner approval and host acceptance. |
| Warehouse | Historical raw receipts and payloads are private and immutable. Per-partition projections verify payloads and preserve availability evidence. Warehouse replay checks the exact split child and retains directory conferences. DuckDB 1.5.6 passed actual Parquet publication, replay and repeatability using the hash-verified local wheel and isolated Python 3.10. All 220 offline tests passed without skips. |
| Research and synchronization | D-04 and DATA-02 continue to govern the protected ending-year-2026 holdout and model admission. The sanitized checkpoint is local for independent GitHub review. No live endpoint was called. |

**Next action.** Review the final deployment checkpoint and authorize the separate offline installation. Authenticated execution requires the bounded historical window and its three conservative account bounds. The broader historical routes and the 2027 operating gate are tracked separately.
