# BBallBayes system state

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Fix the transient host rehearsal archive`. It follows implementation commit `3c29d82102ec10bffd21774af54fb3cd866be580`, based on published `eda84f440f5bbfd8921f1fd7e84100819f41c6ae`. [Workstation rehearsal and canary gate](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md)

| Area | Current state |
| --- | --- |
| Prospective acquisition | S07.P02 was owner-accepted. S07.P03 provides the production HTTPS transport, owner-controlled launch and monitoring, and inactive systemd 249 templates. Manifest evolution, endpoint schema checks, late-final recovery and conservative quota reconciliation were exercised with synthetic fixtures. |
| Offline and host rehearsal | Static system and user unit verification, the kernel clock query, synthetic credential controls, existing peak-day and restart checks and the offline suite were exercised. Owner authorized a transient two-UID System76 probe. The sandbox has one mapped UID and denies the user systemd bus and real peer credentials. The corrected rehearsal archive imports in isolation and refuses unmanaged invocation. The host probe and actual detached timer delivery remain unverified. |
| Canary gate | The proposed manual canary has 15 nominal legs and caps of 18 attempts, 512 MiB and 45 minutes. Exact dates, IDs, reviewed runtime and host evidence must be pinned and separately approved. The operational ledger has not been migrated. [Canary proposal](docs/PROSPECTIVE_CANARY_MANIFEST.json) |
| Historical acquisition and qualification | Ending years 2017–2025 remain retrospective research evidence. Three empty rosters, failed qualified minutes, unknown minutes convention and insufficient independent participation, longitudinal identity and contemporaneous roster evidence remain unresolved. [Verified historical evidence](docs/S05R_HISTORICAL_ACQUISITION.md#verified-historical-capture-and-offline-audit) |
| Controls | D-04, DATA-02, frozen benchmarks, historical forecasts and the shared ceiling remain in force. No authenticated provider access, operational ledger modification, service activation, holdout access or empirical model fitting. |
| Synchronization | Only `data/prospective-acquisition` is designated. The checkpoint is stored in the durable dedicated checkout. GitHub reads work via the connector. Git transport cannot resolve GitHub in the sandbox and escalated command approval is unavailable. |

**Next action.** Record the authorized transient System76 host rehearsal evidence before the independent authenticated canary approval.
