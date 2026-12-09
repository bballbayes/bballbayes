# BBallBayes system state

**Verified 2026-12-09 UTC.** The S02 source review, threshold proposal and offline comparison work are on `feat/s02-independent-qualification`. The accepted S02.01 checkpoint is `478ebf4`. The local work package is identified by the commit subject `S02.02: Prepare independent data qualification`.

| Area | Current state |
| --- | --- |
| Implementation | The private reference builder preserves independent matchup classes, dates and scores. The offline checker compares coverage by independent class, validates participant-linked scores and proposes unique contest crosswalk candidates for review. The source proposal defines a checksum-pinned retrieval route, candidate thresholds and a private interface. [Qualification proposal](docs/S02_QUALIFICATION.md) |
| Deployment | No deployment is recorded. Forecast models, live refresh orchestration, API and clients are pending. |
| Active work | S02.02 awaits approved independent inputs and threshold approval. S02.03 awaits the empirical audit and approval of uses and remediation. S03 has not started. |
| Verification | A clean virtual environment passed the offline requirements install and `pip check`. `python tools/check.py` passed syntax and style checks and all 51 synthetic tests. The documented retrieval recipe passed a mock replay of 18 assets, including checksum failure and out-of-range rejection. `env -u CBBD_API_KEY python3 scripts/check_cbbd_coverage.py --offline --start-season 2017 --end-season 2025` replayed 165 cache hits and 52,756 scored provider finals with zero API attempts. The result reported `no_independent_schedule`. [S01 normalization evidence](completed.md#s0101--historical-data-normalization) |
| Data limitations | No approved independent inputs were available for a real denominator, crosswalk or score comparison. The development cache lacks documented actual completion times and contemporaneous captures at the tested historical cutoff. Provider possession references include anomalously low counts. Ending year 2026 remains protected. |
| Known defects | S01 retained quality reasons for 72 valid finals without a shared estimate. Exact-date contest candidate generation uses the CBBD UTC tip date, so local-date differences and other ambiguous identities require review. |
| Blockers | The NCAA export route needs documented access, retention and commercial-audit rights and a delivery path for season-scoped membership and results snapshots. The SportsDataverse route requires upstream clearance. Kaggle 2025 terms and full 2025 postseason coverage remain unverified. The owner must approve the proposed thresholds before acceptance evaluation. |
| Relevant decisions | D-01 remains provisional and D-02 membership and countability qualification remains open. The approved forecast and operations policies still govern. D-03 through D-06 are open. [Decision register](decisions.md) |

**Next action.** The owner or data custodian supplies or authorizes acquisition of independent 2017–2025 membership and results snapshots with documented use rights and approves or revises the proposed thresholds. [S02 queue](plan.md#s0202--qualify-season-membership-and-contest-scope)
