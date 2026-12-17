# S07.P03 controlled canary recovery

The owner accepted validator commit `d654081d7e580742dadaac2f39f7476d023820ae` after a read-only replay of the quarantined play response. The original canary is closed. Its socket is disabled and inactive, and its response-contract incident is latched. The recovery-only runtime has been tested offline. Its production use remains gated. The owner must separately authorize release installation, incident resolution and a new authenticated run. [Cutover and canary controls](PROSPECTIVE_CANARY_PROVISIONING.md) · [Response contract audit](PROSPECTIVE_WORKSTATION_REHEARSAL.md#pinned-response-contract-audit)

For short owner-executed deployment commands pinned to the independently reviewed release, use the [production recovery deployment runbook](PROSPECTIVE_RECOVERY_DEPLOYMENT.md).

## 1. Freeze the evidence and stage the release

1. Keep the socket inactive, the prior approval closed and other shared-account clients paused. Under the existing account lock, verify the ledger and observation index read-only. Check both integrity and foreign keys, the original lock identity and account fence, final dispositions, zero unresolved attempts and zero unused reservations. Stop on an unexpected writer, attempt, staged object or incident.
2. Preserve the closed approval, predecessor configuration, journal summary, original account observations, exact captures, quarantine and ledger in owner-controlled private storage. Before approved maintenance, take a consistent verified snapshot of both databases and capture files under the same lock. Confirm its hashes and restore procedure. Treat that snapshot as evidence. Operational recovery continues from the current ledger and state.
3. From the review checkout, stage the accepted software from the reviewed Git object in a disposable directory. Compare the fingerprint with the independently reviewed release pin and keep the archive inventory confined to the released files. If installation is separately approved, stage on the production filesystem, verify root ownership and the staged fingerprint, exchange the app directory with the candidate, and retain the prior tree under its rollback path. Verify the live fingerprint again. Keep the socket inactive throughout this maintenance.

```bash
(
    set -euo pipefail
    read -r -p 'Full reviewed recovery commit SHA: ' release
    read -r -p 'Independently reviewed software fingerprint: ' expected
    [[ "$release" =~ ^[0-9a-f]{40}$ && "$expected" =~ ^[0-9a-f]{64}$ ]]
    test "$(git rev-parse --verify "$release^{commit}")" = "$release"
    git merge-base --is-ancestor 111a3de5cbc55298730d6486df32f89b1d0a64fc "$release"
    staged=$(mktemp -d)
    git archive "$release" scripts/prospective scripts/cbbd_cache.py scripts/cbbd_normalization.py \
        scripts/check_cbbd_coverage.py scripts/s05r_preflight.py tools/prospective_worker.py \
        tools/prospective_canary_plan.py deploy/prospective | tar -xf - -C "$staged"
    fingerprint=$(/usr/bin/python3 -IB "$staged/tools/prospective_worker.py" fingerprint)
    test "$fingerprint" = "$expected"
    printf 'Verified software fingerprint %s\nStaged release %s\n' "$fingerprint" "$staged"
)
```

## 2. Prepare a private successor configuration

Read the verified predecessor configuration and retained evidence. Recalculate the software fingerprint with the staged worker. For the corrected release, keep the verified game and team IDs, exact UTC request day, reviewed provider contract digest, role UIDs, partition and state paths. Render the successor configuration offline. Compare its parsed requests and game triples with the predecessor and record the predecessor and successor manifest digests, the canonical successor configuration digest and the exact file SHA-256.

The following offline step writes candidate files in an owner-reviewed private directory outside Git. Supply the staged release path from step 1 and the archived predecessor configuration.

```bash
(
    set -euo pipefail
    umask 077
    read -r -p 'Staged release directory: ' staged
    read -r -p 'Independently reviewed software fingerprint: ' expected
    read -r -p 'Private predecessor configuration: ' predecessor
    read -r -p 'Private candidate directory (mode 0700): ' candidate
    test "$(stat -c '%u:%a:%F' "$candidate")" = "$(id -u):700:directory"
    set -C
    /usr/bin/python3 -IB - "$staged" "$predecessor" "$expected" > "$candidate/dispatcher.candidate.json" <<'PYTHON'
import json
from pathlib import Path
import sys

release, predecessor = map(Path, sys.argv[1:3])
sys.path.insert(0, str(release.resolve()))
from scripts.prospective.configuration import Configuration, code_sha256

document = json.loads(predecessor.read_bytes())
previous = Configuration.from_document(document)
document["manifest"]["code_sha256"] = code_sha256(release)
assert document["manifest"]["code_sha256"] == sys.argv[3]
successor = Configuration.from_document(document)
assert previous.pin != successor.pin and previous.manifest.sha256 != successor.manifest.sha256
assert previous.manifest.contract_sha256 == successor.manifest.contract_sha256
assert previous.requests == successor.requests and previous.canary_games == successor.canary_games
print(json.dumps(document, sort_keys=True))
print(f"predecessor_manifest={previous.manifest.sha256}", file=sys.stderr)
print(f"successor_manifest={successor.manifest.sha256}", file=sys.stderr)
print(f"configuration_sha256={successor.pin}", file=sys.stderr)
PYTHON
    sha256sum "$candidate/dispatcher.candidate.json"
)
```

Installing the successor file and advancing the observation store binding are separate operations. The standard transition requires a clean account. The recovery maintenance command below can advance the binding while the expected response-contract incident is latched. [Manifest succession controls](PROSPECTIVE_WORKSTATION_REHEARSAL.md#review-dispositions)

## 3. Reuse evidence offline

Identify each carried-forward result by original request target, slot, receipt, manifest and payload hash in a private recovery inventory. Verify retained hashes and the ledger disposition, and record the corrected validator result against the exact bytes. Reuse the accepted schedule, roster, ratings, team boxes and player boxes as evidence once the inventory checks pass. Preserve each capture's original times and availability evidence.

Record the owner-verified quarantine replay as a separate offline finding with its own validation time. Link it to the original attempt, receipt, payload hash, contract and corrected software fingerprint. Preserve the original HTTP receipt, quarantine disposition and null availability. Offline validation supplies structural evidence for that one play request. It does not create a prospective observation, restore its availability, or show what a later provider fetch would return. Retain the failed first player-box attempt and the original opening account observation in the history.

### Private recovery plan

Prepare `/etc/bballbayes-prospective/recovery.json` outside Git. Use an exact JSON object with these keys and freeze its canonical digest, `RecoveryPlan.read(document).pin`, for the separate maintenance and live approvals.

| Keys | Required evidence |
| --- | --- |
| `configuration_sha256`, `predecessor`, `original_configuration_sha256` | Canonical successor configuration digest, predecessor manifest digest and canonical original configuration digest. |
| `original_authorization`, `original_begin`, `original_expires` | Exact closed activation identity and UTC window. |
| `validated_at` | Actual UTC time of the owner-verified offline validation. |
| `attempts` | Eight original ledger request IDs in dispatch order, including the original account probe, temporary player-box failure and quarantine. |
| `receipt_sha256` | Six SHA-256 strings in original leg order. Hash the exact stored UTF-8 receipt text for schedule, roster, ratings, team boxes, successful player boxes and the quarantined play response. |
| `authorization`, `not_before`, `expires` | New live activation identity and UTC window. Use a distinct identity and at most 45 minutes in the same UTC quota month, away from the reset guard. |

Stage the plan and maintenance approval as separate root-owned regular files. Use mode `0640` and the existing dispatcher-readable group. Keep the original private evidence and its archived authorization outside Git. Preserve the source configuration unchanged.

## 4. Resolve the incident only under a separate maintenance approval

With the socket disabled and inactive, ensure the broker service is quiescent and the activation file and socket path are absent. Keep other account clients paused. Prepare a private verified backup of the ledger and observation store under the existing account lock before maintenance. Separately authorize `/etc/bballbayes-prospective/recovery-resolution.json` with exactly `configuration_sha256`, `recovery_sha256`, `approved_at` and `authorization`. Use the reviewed digests, a genuine UTC approval time in the preceding 45 minutes and a distinct maintenance identity. Install the reviewed software and successor configuration only under deployment approval. Verify its installed fingerprint before running maintenance.

```bash
sudo -u bballbayes-dispatch /usr/bin/python3 -IB \
    /opt/bballbayes/app/tools/prospective_worker.py resolve-recovery
```

Expect `Recovery manifest and incident resolution recorded.` The command takes the original lock, checks the dispatcher fence and the exact incident, verifies the eight original requests and six original receipts and payloads, and reruns the corrected validator. It blocks socket creation. The manifest binding advances first while the incident still prevents dispatch. The command then records the immutable resolution and compare-and-clears the expected latch in one ledger transaction. Request rows, original receipts and capture and quarantine bytes retain their original values.

On a failure, keep the socket inactive and review the result. If the binding succeeded but the resolution transaction was interrupted, the latch remains and the same maintenance approval can resume within its permitted window. Retain the private approval record. Verify the successor binding, the resolution, the active legacy dispatcher fence and the unchanged original evidence before staging any live activation. If software rollback is needed after binding succession, obtain review for a forward transition preserving both manifest versions and the current ledger.

## 5. Authorize a bounded continuation

The original approval cannot be reused. The recovery runtime verifies the root-owned plan, approved successor, resolution record and both final matchups before any live request. The five carried captures retain their original availability evidence. The quarantined play retains its original null availability and provides offline structural evidence. New captures retain their actual acquisition and validation times.

Under separate authenticated authorization, use the existing live approval procedure in the provisioning runbook with `"mode": "recovery"`, an additional `recovery_sha256` string matching the canonical plan digest, and the plan's exact identity and UTC interval. Set `job_limit` to `18` and apply the existing quota bounds, zero-cost rule, protected holdout exclusion and at most 512 MiB. Keep the periodic timer disabled. Once specifically approved to open the manual socket and execute the recovery, use the canary identity.

```bash
sudo -u bballbayes-canary /usr/bin/python3 -IB \
    /opt/bballbayes/app/tools/prospective_worker.py recovery
```

The nine new nominal requests are a fresh opening `/info`, the other game's play response, both substitutions, both lineups, both recruiting requests and a fresh closing `/info`. Account observations reconcile automatically against the shared ledger. The original eight attempts plus nine new nominal requests leave one possible retry, for ten new and 18 cumulative at most. Resume within the same activation to reuse completed slots, including an already verified opening probe. Fresh evidence or a different live plan requires separate review if the approved carry-forward evidence is unavailable.

Expect `canary-complete` only after all new legs and both recovery probes have verified. Review the separate counts for reused captures and offline validation, and keep the protected history private. Stop on scope, quota, contract or integrity anomalies, an exhausted cap or expiry. Close the activation and verify the socket is inactive after the run.

If the execution window expired before any recovery attempts, use the separately approved [Gate 3 renewal procedure](PROSPECTIVE_RECOVERY_DEPLOYMENT.md#renew-the-expired-execution-window). The original resolution and successor manifest remain the source of authority for evidence. The renewed execution approval independently pins the runtime and current window.
