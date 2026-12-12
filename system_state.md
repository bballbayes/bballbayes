# BBallBayes system state

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Add a one-attempt CBBD discovery runner`, based on local `3756b1d`. [Owner-run discovery](README.md#one-time-cbbd-discovery) · [Canary provisioning and rollback](docs/PROSPECTIVE_CANARY_PROVISIONING.md)

| Area | Current state |
| --- | --- |
| Host rehearsal | The owner accepted the synthetic System76 rehearsal. The host journal confirmed cross-UID authentication, kernel denials, dummy credential delivery, clock synchronization, transient timer execution and service termination. |
| Discovery | The standalone owner runner is pinned to the December 6, 2026 UTC day in ending year 2027. It uses the original account lock and legacy ledger, requires current dashboard evidence and a reviewed season-specific Division I crosswalk, and allows one attempt with zero retries. Offline verification completed. The live request and matchup report are pending. |
| Canary | The offline broker enforces 15 ordered legs, including distinct opening and closing account probes, and bounds resumed work to the original 45-minute approval, 18 aggregate attempts and 512 MiB. The tracked policy pins the order and reviewed software. The owner must privately pin the real 2027 matchup day, final game and side IDs, contract digest, host UIDs and dated account bounds. |
| Operations | Provisioning, original-ledger handover and rollback, private paths and credential delivery are prepared for the owner. The live ledger and provider were untouched. Production units remain unprovisioned. Boot, logout and storage-unlock evidence remains pending for persistent activation. |
| Research controls | D-04, DATA-02, the protected ending-year-2026 holdout, archived benchmarks, qualification findings and all model and release gates remain in force. |
| Synchronization | The discovery checkpoint is local on `data/cbbd-discovery` under the owner’s local-commit scope. The prior canary checkpoint retains its pending synchronization status. |

**Next action.** The owner prepares the private discovery inputs and runs the single request from the local terminal.
