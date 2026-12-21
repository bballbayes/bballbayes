# S07.P04 · Monthly acquisition plan

**Proposal, 2026-12-21 UTC.** Start a fresh historical sweep. Keep the old 17 requests, approvals, receipts and charges intact. The owner reports a valid empty `/ratings/history` 200, ledger integrity OK and zero incidents, unresolved attempts or outstanding reservations. There is nothing to clear. Leave the prior job closed. No attempt-specific recovery, approval succession or import of previous successes is needed. This plan authorizes no traffic.

## The smallest useful system

Use one serial downloader, the existing private SQLite ledger and lock, and immutable files. Run the same downloader for backfill and refresh, one approved partition per invocation. A timer runs the current schedule when authorized. Backfill yields to due refreshes. A separate offline command reads the files for schema checks, coverage and eventual qualification. Downloading must work with that command disabled.

**Once per UTC month**, the owner approves one scope file containing allowed partitions, seasons, routes and selectors, refresh cadence, attempt and byte limits, outside commitments and authorized retention. Keep its digest and the actual software version on each attempt. Reuse it for restarts, retries, splits, duplicate downloads and routine software fixes within scope. A scope increase needs approval. At month end pause until the next approved file exists. No six-hour renewals, predecessor chain, nonempty sentinel gate or manual sign-off per run. Keep the old short-window permissions confined to the old jobs.

The 500,000-call plan is shared. Retain the [400,000 project ceiling](../decisions.md#d-02--forecast-eligibility-timing-and-corrections), the lower owner limit, verified remaining provider capacity and outside commitments. Protect current work from backfill with at least the existing 7,224-call reserve, increased to cover the approved current workload. Count prior usage once. Use the existing automatic `/info` and header reconciliation, pacing and reset guard. No routine dashboard entry.

## What happens to a request

1. Generate a deterministic key from partition, route, normalized selectors and sweep or due time. Default to a dry run. Before sending, check the monthly scope, credential boundary, quota, free space and allowed query. Use the existing dispatcher identity, HTTPS transport, account lock and legacy fence.
2. Record a new start before each send. Count retries, subdivisions, probes and interrupted sends. Store the bounded data response privately as soon as its partition is proven. Write an immutable receipt with the attempt and query, UTC start and receipt times, HTTP status, byte count, SHA-256, source and policy versions, safe quota fields and outcome. Exclude credentials, full headers and raw account responses.
3. Treat the starts and receipts as append-only history. Reuse the ledger's one-time result field as an index. No second quota ledger or mutable coverage database. Resume by skipping finished keys in the same sweep. A new sweep may download everything again. If interrupted, finish from a matching durable receipt or record an unknown, possibly charged outcome and retry under the remaining limit. Never erase or refund an ambiguous send. Stop if quota or evidence cannot be reconciled.
4. Run detailed schema and quality checks offline. Append findings by receipt hash and validator version. Isolate unexpected schemas from usable records and replay them locally after fixes. Keep the raw bytes intact. Only a qualified manifest may feed modeling. Report counts per season and endpoint for scheduled, captured, empty, quarantined, failed, blocked and pending work. A finished sweep can still have missing data.

| Observation | Action |
| --- | --- |
| Valid 200 with an empty collection | Save the exact response as `empty`, finish this key and continue. No immediate retry. A later scheduled snapshot is independent. Empty never establishes coverage or zero-valued statistics. |
| Unexpected schema with proven partition | Retain privately, mark quarantined and continue independent queries. Block only work that needs missing identity or schedule evidence. |
| Cap reached or oversized window | Split only where the selector supports safe disjoint windows. Keep capped parent evidence, bound depth and flag unsplittable gaps. |
| Timeout, transient 5xx or confirmed concurrency limit | Back off, honor Retry-After, allow at most three starts per key. After exhaustion record a gap and move on. Pause a persistently failing route. Stop on a sustained cross-route outage. |
| Invalid credentials, quota mismatch or exhaustion, untrusted clock, partition risk, disk or ledger failure | Stop affected dispatch immediately, retain safe diagnostics and expose the reason. Never retry a hard failure as a schema exception. |

Prove scope before durable retention. Explicitly allow ending years 2017–2025 for history and separately approved 2027 for current work. Keep their directories and process access separate. The protected ending-year-2026 partition remains inaccessible to both at the OS level. Check echoed season or class year, dates and schedule-bound game IDs, including teams where available. Known nonfinal games can be retained within approved schedule scope and excluded later. Unknown, mixed, protected or unprovable scope gets redacted evidence only. An invalid body, a zero-byte reply and a valid empty array are different outcomes.

## Delivery order

1. **Ship the historical downloader first.** Reuse `transport.py`, `ledger.py`, `filesystem.py`, the existing schedule evidence and query builders. Replace the historical authorization and sentinel loop with the monthly check and ordinary iteration. Separate scope checks from `schemas.py`. Remove the nonempty requirement from both completion and audit in the new path. Prove that an empty ratings response followed by a valid request completes unattended, survives restart and remains visible in the summary.
2. **Start the full core sweep and current refresh.** Use monthly schedule windows, seasonal teams, directory, rosters and both recruiting endpoints, then daily team boxes, player boxes and ratings across each season's first-to-last-final span. Seed from the existing schedule and extend from newly verified in-scope schedule records. Reuse `queue.py` for current due times and late finals. Give the separately authorized 2027 schedule priority every two hours in season, rosters daily, ratings twice daily, recruiting weekly and boxes after finals with one-day and seven-day revisions. Record actual capture times. Preserve the [existing shadow acceptance checks](PROSPECTIVE_ACQUISITION_SPEC.md#implementation-phases-and-acceptance).
3. **Add events while core qualification proceeds offline.** Request plays per positively identified historical final, then substitutions and lineups per supported 2024–2025 final. Use the same routes for current final follow-ups when authorized. Add the remaining rights-cleared metadata, polls, media, ratings and season statistics from the [endpoint inventory](CBBD_HISTORICAL_AND_INCREMENTAL_PLAN.md#endpoint-catalog-and-acquisition-disposition) as simple selectors. Keep unresolved cycle, unfiltered and restricted routes out. Reuse existing offline audits and Parquet export where helpful. Warehouse work never blocks acquisition.

### Why direct downloads suffice

| Initial historical workload | Nominal requests |
| --- | ---: |
| Nine seasons × 12 schedule windows and five season/class requests | 153 |
| Three daily families × 1,316 dates | 3,948 |
| Plays for 52,756 provider-proxy finals | 52,756 |
| Substitutions and lineups for 12,535 modern finals | 25,070 |
| **Total** | **81,927** |

At two to four seconds per start this is approximately 46–91 serial hours. Propose **100,000 historical starts** for the first month if available, with a separate current allocation. Actual capacity and timing depend on the monthly approval and observed throughput. Probes, retries, subdivisions, extra dates and additional families consume headroom. Check actual disk growth throughout and carry unfinished work forward. The current allowance, storage budget and fresh quota bounds belong in the monthly approval.

**Acceptance.** Test empty and malformed responses, independent continuation, exhausted retries, saturation, crash and resume, repeated downloads, original evidence preservation, month rollover, shared-account ceilings and disk exhaustion. Require one accounted outcome per start after reconciliation, hash-verifiable retained bodies, no credential exposure, zero protected requests or file reads, and no unqualified model inputs. Report coverage gaps separately from runner health.
