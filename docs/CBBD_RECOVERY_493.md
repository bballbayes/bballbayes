# Historical Batch 1 operator gates for attempt 493

**Prepared offline on 2026-12-21 UTC.** The owner reported review of `4da0a74723bdb490d9f2bed23cd629b8e7accc39`. These procedures keep that application unchanged. The [diagnosis](CBBD_HISTORICAL_VALIDATION.md) remains a reconstruction. Production review, installation, incident disposition and execution are distinct actions. No command in this document has been run against the production ledger.

## 1. Offline installation only

Use the private workstation block generated from [install-493.sh](../deploy/historical/install-493.sh) with the exact local checkout, schedule and pinned plan and supplement digests. It includes the two maintenance helpers. Run it only under installation authority with the historical and prospective senders quiescent. No credential, timer or service activation is required. The installer verifies the original historical fingerprint `c9017df7c35c57d26b8e920637d5edcb63dce0ba792780b795e465ef12165ebd`, release tar SHA-256 `461c90eba1f78d2c1b2062ba85ad3b2eb5a7e0fc276a4f4f28e67d4e6c341519` and corrected fingerprint `76fd3614ead86c9b9eadc34a2f39a689ad9e3579a9e5c61150dd40cdc49e9c14`.

The private backup at `/var/lib/bballbayes-prospective/backup-493` contains the old app, controls including approval hard links, ledger and historical tree. The installer holds both the administration lock and the original pilot lock. It rejects journal files and verifies file comparisons, checksums, backup database integrity, foreign keys, fence, incident, original head, activation marker and lock identity before the switch. Only the historical application and its execution software binding are replaced. New files include the supplement, maintenance controls and two separately verified helpers. The old app remains at `/opt/bballbayes-historical/before-493`. Preserve protected storage and the backup. Keep the application closed if any check fails.

A switch failure triggers restoration of the old app and execution file when possible. After any interruption, inspect both fingerprints and the archived controls before further maintenance. Never restore a stale database, replace the lock, change approval history, discard receipts or remove a decision file to permit a retry. Preserve partial files for owner review. The backup directory deliberately blocks repeated installation.

## 2. Read-only production review

```bash
sudo /bin/bash /opt/bballbayes-historical/gates-493.sh review
```

This verifies the backup and installed files and calls the corrected `review-493` implementation as the dispatcher under the original account lock. Expect five starts ending at 493, three captured bodies, the original bodyless validation failure, zero outstanding capacity or unresolved work and the original software-bound approval. The output includes the original UTC expiry, predecessor and five-attempt digests, 1,995 remaining starts and one possible charge. Keep output private. No operator needs to copy a digest. A discrepancy requires investigation.

## 3. Separate owner authorization for resolution only

Wait for the original approval to expire. The trusted clock minus its uncertainty must reach that timestamp. Require explicit owner authorization to resolve this incident, after review of the private evidence and uncertain charge. The following command is the privileged decision, separate from execution.

```bash
sudo /bin/bash /opt/bballbayes-historical/gates-493.sh authorize-resolution-of-493-only
```

The wrapper repeats review and seals a root-owned no-replacement decision under the historical controls. The [maintenance helper](../deploy/historical/recovery_493.py) accepts only this decision within five minutes, with the expected software, schedule, plan, original activation, failure, prefix and closed account state. Under the existing account lock and an immediate transaction it repeats verification, changes only the fenced `historical-validation` latch and verifies the unchanged prefix before commit. The wrapper seals the matching completion record and verifies it read-only. A stale decision, an interrupted pair of records, a different incident or an extra start stops the procedure. Neither resolution nor review loads a credential or starts a service.

The original request remains metered with no reported balance. The existing ledger deducts every metered start after its last verified balance. It therefore reserves the possible charge for 493 once. The next verified observation must reconcile with the allowable interval. Preserve uncertainty about the actual charge. Do not add 493 to nonledger bounds, credit a refund, invent a balance, or edit the failed result.

## 4. Separate owner authorization for bounded execution

Only after a successful resolution, current entitlement and retention review, and explicit execution authority, run the following command at a workstation terminal.

```bash
sudo /bin/bash /opt/bballbayes-historical/gates-493.sh authorize-bounded-batch-1-successor
```

Enter three space-separated upper bounds in order for current-month nonledger project attempts, outside project commitments and outside shared metered commitments. Use reviewed evidence. Exclude the built-in 7,224 reserve from both commitments. Same-month bounds cannot decrease. The [wrapper](../deploy/historical/gates-493.sh) verifies the decision and completion pair, obtains the schedule and prefix pins, builds the reviewed `candidate --renew` and hands it to the archived release's activation script. The old approval must have expired. The limit is six hours or five minutes before UTC billing reset, whichever comes first.

The inherited ceiling stays **2,000 total with five already issued**. At most 1,995 starts remain across probes, retries, split children and future windows. The old probe and three captures are reused. A stale lease requires a counted refresh. Only the exact failed slot receives the validation retry at ordinal two. A new validation failure stops again. The 6 GiB workspace, zero incremental cost and quota gates remain. Require closed approval, inactive unit and `audit-pass` at completion. An interrupted successor must follow the [existing renewal procedure](CBBD_HISTORICAL_BATCH_EXECUTION.md#gate-2-one-bounded-authenticated-authorization) after expiry with its existing evidence pins. Never replay this one-time transition.
