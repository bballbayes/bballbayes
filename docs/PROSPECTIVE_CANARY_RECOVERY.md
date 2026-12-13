# S07.P03 controlled canary recovery

The owner accepted validator commit `d654081d7e580742dadaac2f39f7476d023820ae` after a read-only replay of the quarantined play response. The original canary is closed. Its socket is disabled and inactive, and its response-contract incident is latched. This procedure prepares a recovery for independent review. The owner must separately authorize release installation, incident resolution and a new authenticated run. [Cutover and canary controls](PROSPECTIVE_CANARY_PROVISIONING.md) · [Response contract audit](PROSPECTIVE_WORKSTATION_REHEARSAL.md#pinned-response-contract-audit)

## 1. Freeze the evidence and stage the release

1. Keep the socket inactive, the prior approval closed and other shared-account clients paused. Under the existing account lock, verify the ledger and observation index read-only. Check both integrity and foreign keys, the original lock identity and account fence, final dispositions, zero unresolved attempts and zero unused reservations. Stop on an unexpected writer, attempt, staged object or incident.
2. Preserve the closed approval, predecessor configuration, journal summary, original account observations, exact captures, quarantine and ledger in owner-controlled private storage. Before approved maintenance, take a consistent verified snapshot of both databases and capture files under the same lock. Confirm its hashes and restore procedure. Treat that snapshot as evidence. Operational recovery continues from the current ledger and state.
3. From the review checkout, stage the accepted software from the reviewed Git object in a disposable directory. Compare the fingerprint with the pin below and keep the archive inventory confined to the released files. If installation is separately approved, stage on the production filesystem, verify root ownership and the staged fingerprint, exchange the app directory with the candidate, and retain the prior tree under its rollback path. Verify the live fingerprint again. Keep the socket inactive throughout this maintenance.

```bash
(
    set -euo pipefail
    release=d654081d7e580742dadaac2f39f7476d023820ae
    staged=$(mktemp -d)
    git archive "$release" scripts/prospective scripts/cbbd_cache.py scripts/cbbd_normalization.py \
        scripts/check_cbbd_coverage.py scripts/s05r_preflight.py tools/prospective_worker.py \
        tools/prospective_canary_plan.py deploy/prospective | tar -xf - -C "$staged"
    fingerprint=$(/usr/bin/python3 -IB "$staged/tools/prospective_worker.py" fingerprint)
    test "$fingerprint" = a10ec247905aed792197cff1d5cb133c9e0c2de4ce21073b1f02289ec17eb6c8
    printf 'Verified software fingerprint %s\nStaged release %s\n' "$fingerprint" "$staged"
)
```

## 2. Prepare a private successor configuration

Read the verified predecessor configuration and retained evidence. Recalculate the software fingerprint with the staged worker. For the corrected release, keep the verified game and team IDs, exact UTC request day, reviewed provider contract digest, role UIDs, partition and state paths. Render the successor configuration offline. Compare its parsed requests and game triples with the predecessor and record the predecessor and successor manifest digests, the canonical successor configuration digest and the exact file SHA-256. A recovery-only runtime, if later implemented, needs its own reviewed software and request-plan pin.

The following offline step writes candidate files in an owner-reviewed private directory outside Git. Supply the staged release path from step 1 and the archived predecessor configuration.

```bash
(
    set -euo pipefail
    umask 077
    read -r -p 'Staged release directory: ' staged
    read -r -p 'Private predecessor configuration: ' predecessor
    read -r -p 'Private candidate directory (mode 0700): ' candidate
    test "$(stat -c '%u:%a:%F' "$candidate")" = "$(id -u):700:directory"
    set -C
    /usr/bin/python3 -IB - "$staged" "$predecessor" > "$candidate/dispatcher.candidate.json" <<'PYTHON'
import json
from pathlib import Path
import sys

release, predecessor = map(Path, sys.argv[1:])
sys.path.insert(0, str(release.resolve()))
from scripts.prospective.configuration import Configuration, code_sha256

document = json.loads(predecessor.read_bytes())
previous = Configuration.from_document(document)
document["manifest"]["code_sha256"] = code_sha256(release)
assert document["manifest"]["code_sha256"] == "a10ec247905aed792197cff1d5cb133c9e0c2de4ce21073b1f02289ec17eb6c8"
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

Treat installing a configuration file and advancing the observation store binding as separate operations. The existing transition checks for a quiescent dispatcher, verifies ledger and store evidence and records the predecessor and successor without rewriting historical observations. It rejects a latched incident. The later approved transition must reference the exact predecessor and successor and supersedes open predecessor slots. The revised software alone cannot make the old authorization current. [Manifest succession controls](PROSPECTIVE_WORKSTATION_REHEARSAL.md#review-dispositions)

## 3. Reuse evidence offline

Identify each carried-forward result by original request target, slot, receipt, manifest and payload hash in a private recovery inventory. Verify retained hashes and the ledger disposition, and record the corrected validator result against the exact bytes. Reuse the accepted schedule, roster, ratings, team boxes and player boxes as evidence once the inventory checks pass. Preserve each capture's original times and availability evidence.

Record the owner-verified quarantine replay as a separate offline finding with its own validation time. Link it to the original attempt, receipt, payload hash, contract and corrected software fingerprint. Preserve the original HTTP receipt, quarantine disposition and null availability. Offline validation supplies structural evidence for that one play request. It does not create a prospective observation, restore its availability, or show what a later provider fetch would return. Retain the failed first player-box attempt and the original opening account observation in the history.

## 4. Resolve the incident only under a separate maintenance approval

The reviewed release fails closed on a latched incident. Its manifest transition and unfence paths require a clean account, and it has no owner incident-resolution command. Before authorizing maintenance, independently review a narrowly scoped operator procedure that:

- Takes the original account lock while all senders are quiescent. Verifies the exact incident and triggering attempt, the evidence hashes, the closed authorization, the dispatcher fence, the absence of unresolved sends or reservations, and the reviewed successor.
- Records an immutable private resolution with the incident, original attempt and receipt references, corrected evidence, owner authorization and resolution time. Any separately approved release of the live incident latch must verify the expected incident before changing it and leave the legacy dispatcher fence in force.
- Runs the supported manifest transition only after the account is transition-ready. Verifies the successor binding, unchanged request history and unchanged original capture and quarantine evidence. If a stage fails, keep the socket inactive and return to owner review. Once a successor has been recorded, any software rollback requires a reviewed forward transition plan that preserves both manifest versions and the current ledger.

The offline replay alone closes neither the incident nor the original canary's endpoint coverage.

## 5. Authorize a bounded continuation

The original authorization is closed and expired. The installed manual runner derives new slot IDs from the configuration and authorization, and requires all 15 legs under the same approval. It has no carry-forward mode. A fresh full sequence in the same month would require at least 23 cumulative prospective attempts after the eight already issued, above the 18-attempt ceiling. Keep dispatch disabled under the current runner.

The preferred follow-up is a separately reviewed recovery-only implementation and pin. It must verify approved carry-forward evidence against the original receipt and ledger and keep reused captures and offline replay results distinct from newly issued observations. It must pass offline tests for exact route order, state-binding change, tampered or absent evidence, expiry, restart, incident latching and aggregate accounting. Require the reused schedule receipt to establish both pinned final games and participant IDs before any game-ID route. The recovery-only acceptance report must verify which of the 15 original legs the old and new evidence covers. Freeze the exact authorization interval, account commitments, game selectors, software fingerprint and contract before any live execution.

| Recovery plan | Remaining nominal authenticated requests | Cumulative minimum |
| --- | ---: | ---: |
| Accept the offline play result for that original leg's structural evidence | 9 | 17 |
| Require a new live response for the quarantined leg | 10 | 18 |

The nine-request plan consists of a fresh opening `/info`, the other game's play response, both substitution requests, both lineup requests, both recruiting requests and a fresh closing `/info`. Both account observations must reconcile automatically against the shared ledger within the new window. The first plan leaves at most one additional attempt within the cumulative cap. The second leaves zero. If any other leg loses its approved carry-forward evidence, stop and review feasibility before reserving anything.

A separate owner authorization must limit the recovery to 18 cumulative attempts including the original eight, 45 minutes for the new window, 512 MiB including retained workspace evidence, and zero incremental cost. Keep the existing scope checks and the protected holdout exclusion. Keep the timer disabled. Stop on a quota, scope, contract or integrity anomaly, an exhausted cap or an expired authorization. Record outgoing attempts and new receipts normally, close the manual window, and verify the socket is inactive. Report reused, offline-revalidated and newly captured evidence with their original provenance.
