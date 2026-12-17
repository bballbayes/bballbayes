# S07.P04 bounded historical acquisition

The owner accepted the acquisition design at `98a9aa4fa1dc3ba10e2dc895dad221d47812e816`. This checkpoint implements the first batch offline. An authenticated run requires a separately authorized deployment and a single active batch approval.

## First batch

| Control | Bound |
| --- | --- |
| Development data | Explicit ending years 2017–2025. Box rows also need a game ID and UTC start date from the pinned positive schedule |
| Data requests | 1,449 nominal across seven endpoint families. Opening and closing account observations bring the total to 1,451 nominal including quota probes |
| Sentinel gates | 17 first-in-era queries across the represented route and era pairs. A nonempty, scope-checked capture is required for each before the remaining work starts |
| Attempts | 2,000 cumulative starts, including probes, retries, saturated parents and split children. Up to three starts for one logical request. Up to 120 starts or ten minutes per lock tranche |
| Reserved current-season capacity | At least 7,224 attempts and 7,224 shared metered calls above separate outside commitments. All starts still count against the shared project and account ceilings |
| Quota evidence | Opening and closing authenticated `/info`, additional account observations only when the shared lease goes stale, and conservative reconciliation against the existing ledger |
| Storage and cost | 6 GiB private raw workspace, existing disk-free margin, Tier 6 shared pool, $0 incremental cost |
| Authorization | One frozen query plan and one explicit UTC window within a billing month. The original lock, fence and incident guard apply |
| Time | Approximately 48 minutes of minimum serial pacing for nominal starts, around 1.6 hours at four seconds per start, before interruptions and retries |

The repair phase covers the approved missing team-box dates, player-box dates and roster seasons. The bulk phase covers the season directory, recruiting players and teams, and one ratings snapshot per day in the frozen first-to-last-final ranges. Sentinel saturation and ordinary saturation on the two box routes invoke nonoverlapping UTC splits in the same approval. Those routes expose date bounds. The other first-batch routes expose no reviewed pagination or subdivision, so saturation there stops the batch. Temporary transport or provider failures use bounded backoff and retain the charged-attempt upper bound. Scope, fence, quota and evidence failures require review. Empty bulk results remain explicit coverage observations. Candidate rows never confer Division I membership or verified historical availability.

## Private preparation

Run the following offline in the reviewed checkout. Supply the existing private gap manifest and archived OpenAPI file as absolute paths. Keep the draft directory outside Git.

```bash
umask 077
stage="$(mktemp -d "${TMPDIR:-/tmp}/bballbayes-historical.XXXXXXXX")"
python3 tools/historical_acquisition.py prepare \
  --inventory "$inventory" --contract "$contract" --workspace "$stage"
python3 tools/historical_acquisition.py fingerprint
```

The owner verifies the bounds for potential nonledger attempts and outstanding outside project/shared metered commitments. The enabled copy of the template requires the three integer bounds, a UTC start and expiry, and the frozen plan pin. The draft is disabled with these fields unset. During an approved deployment, install `plan.json`, `inventory.json`, `contract.json`, `execution.json` and the active `approval.json` under `/etc/bballbayes-prospective/historical` as root-owned, group-readable 0640 files limited to the dispatcher group. The execution file has exactly `plan_sha256` and `code_sha256`. Provision the dedicated `historical-2017-2025` workspace as dispatcher-owned 0700. Use the same mounted systemd credential source and SQLite account lock as the existing dispatcher. Validate the new software fingerprint before installing either execution pin. The running prospective release keeps its own activation and pinned software identity.

After explicit authenticated batch approval, a transient owner launcher can repeat the following loop as the dispatcher within a bounded systemd unit with the historical workspace and ledger writable, the existing `LoadCredential` source and the same sandbox restrictions as the existing dispatcher. The loop allows the current-season dispatcher to take the lock between tranches. No unit installation or scheduler is needed.

```bash
while :; do
  if /usr/bin/python3 -I /opt/bballbayes-historical/app/tools/historical_acquisition.py run; then
    break
  else
    code=$?
    [ "$code" -eq 75 ] || exit "$code"
  fi
  sleep 5
done
```

Exit 0 means the closing probe reconciled. Exit 75 means the original lock was occupied or execution paused at a tranche boundary. An expired approval, exhausted attempt or storage capacity, unresolved send, validation failure, sentinel failure or quota anomaly stops automated continuation. The private approval remains subject to the controls on each send. The owner closes and archives the approval after completion or an anomaly. A completed batch under a still-active approval reopens no requests.

## Progress and warehouse

Use `status` or `warehouse` as the owner of the private ledger snapshot and capture root. Both inspect a consistent read-only snapshot acquired under the original lock and use explicit paths.

```bash
python3 tools/historical_acquisition.py status \
  --inventory "$inventory" --contract "$contract" --plan "$stage/plan.json" \
  --ledger "$ledger_root" --raw "$historical_root"
```

For Parquet, replace `status` with `warehouse` and add `--destination "$private_warehouse_root"`. The optional DuckDB package is needed only for export. The exporter revalidates hashes and scope, stages private Zstandard Parquet tables for receipts, observations and deduplicated row versions, and publishes an immutable checksummed generation. Repeated bytes retain separate attempt receipts. Historical availability is NULL. The same schema is available for existing verified 2027 observations with `warehouse-current --ledger "$ledger_root" --raw "$current_2027_root" --destination "$current_warehouse_root"`. The current export preserves the captured availability evidence and omits saturated and quarantined bodies. It takes the original lock for a consistent read, so use an offline maintenance interval. Keep historical and 2027 roots physically separate when registering analytical views. Build strict as-of relations only from rows with a verified availability time and use the historical relation for retrospective work. No protected partition is an input.

The broader endpoint catalog remains the roadmap for subsequent batches. High-volume plays, substitutions, lineups, unfiltered catalogs, additional low-frequency families and production warehouse qualification require their reviewed selectors, sentinel coverage and capacity checks. The existing prospective planner continues to own 2027 due slots, late finals and versioned current-season captures under its own authorization. Persistent scheduling still has a separate approval and host acceptance gate.
