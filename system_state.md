# BBallBayes system state

**2026-12-22 UTC · S07.P04.** Local subject `S07.P04: Distinguish monthly quota stops and verify receipt evidence offline`, based on installed `f1218d6`. [Investigation](completed.md#s07p04--monthly-quota-diagnostics)

| Area | Current state |
| --- | --- |
| Deployment | The deployed monthly historical downloader stopped at 17:55:49 UTC on December 21. The journal records 85 starts, 41 captures, 43 empties and 81,843 pending. No later start appeared in the available journal. Local diagnostics have not been deployed. |
| Limits | The owner confirms a 500,000-call subscription and 100,000 historical attempts. The project ceiling, current reserve, outside commitments and verified provider balance still apply. The historical allocation has 99,915 unused starts at this checkpoint. |
| Verification | 18 focused tests and 249 full offline tests passed without skips. The staged release reproduced the 81,927-query plan. |
| Blocker | The installed release conflates balance discrepancies with provider 429 stops. Host permissions and the sandbox prevent ledger and receipt inspection. The provider balance, HTTP status and exact cause remain unverified. No incident has been cleared. |
| Scope | DATA-07 and DATA-02 remain in force. Historical data stay private and unqualified. No authenticated requests, production changes, protected season access, separate 2027 work or publication. |

**Next action.** Obtain the [read-only quota report](README.md#s07p04-monthly-historical-downloader) from the stopped host before deciding on any correction to dispatch or resumption.
