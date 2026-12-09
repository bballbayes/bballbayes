# Historical data qualification proposal

**2026-12-09 UTC.** This proposal covers men's basketball seasons ending in 2017–2025. D-01 source qualification and the remaining D-02 membership and countability decisions await owner review. The offline tooling has synthetic verification. No approved independent data was available for an empirical comparison.

## Source and retrieval decision

1. Request two coordinated exports from NCAA Research and NCAA Statistics. Ask for program-season identity and sport division, including independents, reclassifying and inactive programs, and for contest-level results including countability, event, participant IDs, dates, played scores and administrative dispositions. Ask for both sides of mixed-division games, year-specific scope definitions and per-team schedule totals. Get written terms for access, private retention, commercial validation, derived aggregates and any permitted display or redistribution. The publicly posted NCAA.org terms alone do not grant the needed commercial permissions. Retain the provenance of the exact exports and the rights grant in the private manifest. [NCAA Research](https://www.ncaa.org/what-we-do/research/) · [Men's Basketball Statistics & Records](https://www.ncaa.org/championships/statistics-and-records/mens-basketball/) · [NCAA.org terms](https://www.ncaa.org/terms-of-service/)
2. If upstream permission expressly covers the archive, SportsDataverse is the repeatable bulk candidate with individually addressable team and schedule assets. Its CC BY 4.0 notice covers its own rights. The documented team export provides team name, ID, season and conference. The schedule exposes contest ID, date, home, away and scores. Confirm opponent and phase coverage and reconcile the team feed to official sport-specific evidence before assigning classifications. Use an owner-authorized retrieval method with the 18 season-specific assets, each pinned to a verified SHA-256. For each of `ncaa_mbb_team_ids` and `ncaa_mbb_schedule`, use the corresponding release tag and asset name `<tag>_<ending year>.csv.gz`. Record the asset URL, provider checksum, retrieval date and checksum of the stored bytes. Revisions published at the same URL require a new snapshot. [Data release and license](https://github.com/sportsdataverse/ncaa-mbb-hoops-data#license) · [NCAA data schemas](https://py.sportsdataverse.org/docs/mbb/reference/loaders/ncaa)
3. Prioritize Kaggle's 2025 edition for a supplementary Division I score comparison. The official data page identifies the dataset as CC BY 4.0, which permits commercial reuse with attribution. Verify the full 2025 competition-specific access and use conditions for the exact files. Accept competition terms or authenticate only with separate authorization if required. List files with `kaggle competitions files march-machine-learning-mania-2025` and retrieve individual reviewed files with `kaggle competitions download march-machine-learning-mania-2025 -f FILE -p PRIVATE_DIR`. Pin and inspect `MTeams.csv`, `MSeasons.csv`, `MRegularSeasonCompactResults.csv`, `MNCAATourneyCompactResults.csv` and `MSecondaryTourneyCompactResults.csv` where supplied. Verify each file's ending-year and contest scope before use. Require documented 2025 postseason completeness before using that edition for full-season comparisons. Kaggle team spans can help find identities for review. [2025 data and license label](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/data) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [2025 rules](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/rules) · [Kaggle CLI](https://github.com/Kaggle/kaggle-cli/blob/main/docs/competitions.md)

Wikidata's structured data has explicit CC0 terms and can supply alias leads. This review found no complete, dated men's basketball division roster or completed-contest ledger there. The publicly demonstrated Google BigQuery NCAA dataset carries noncommercial restrictions in its published dataset description captured by Berkeley course material. Its commercial reuse would require an additional grant. This review used public documentation and metadata. [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) · [BigQuery dataset description, p. 9](https://cs145-fa20.github.io/docs/Getting_Started_with_BigQuery.pdf#page=9)

The [development checksum list](sportsdataverse-ncaa-mbb-2017-2025.sha256) records the SHA-256 values published for all 18 candidate assets. The digests identify the candidate bytes for later verification. Their presence leaves the underlying use rights and content coverage pending. [Schedule release metadata](https://github.com/sportsdataverse/sportsdataverse-data/releases/expanded_assets/ncaa_mbb_schedule) · [Team ID release metadata](https://github.com/sportsdataverse/sportsdataverse-data/releases/expanded_assets/ncaa_mbb_team_ids)

After approval of the archive route and its asset versions, run this in Bash with `reference_dir` set to an existing private directory outside Git. From the repository root copy the [development checksum list](sportsdataverse-ncaa-mbb-2017-2025.sha256) to `"$reference_dir/approved-digests.txt"` if those are the approved versions. The command checks the complete list before retrieving any asset, verifies each download and publishes into a fresh private directory.

```bash
(
    set -euo pipefail
    umask 077
    cd "$reference_dir"
    declare -A approved
    while read -r digest asset extra; do
        [[ "$digest" =~ ^[0-9a-f]{64}$ && -z "$extra" ]]
        [[ "$asset" =~ ^ncaa_mbb_(schedule|team_ids)_(201[7-9]|202[0-5])\.csv\.gz$ ]]
        [[ ! ${approved[$asset]+present} ]]
        approved[$asset]=$digest
    done < approved-digests.txt
    [[ ${#approved[@]} -eq 18 ]]
    snapshot=$(mktemp -d ./sdv-2017-2025.XXXXXX)
    for tag in ncaa_mbb_team_ids ncaa_mbb_schedule; do
        for season in {2017..2025}; do
            asset="${tag}_${season}.csv.gz"
            url="https://github.com/sportsdataverse/sportsdataverse-data/releases/download/$tag/$asset"
            curl --fail --silent --show-error --location --proto '=https' \
                --output "$snapshot/$asset.partial" "$url"
            printf '%s  %s\n' "${approved[$asset]}" "$snapshot/$asset.partial" | sha256sum --check
            mv "$snapshot/$asset.partial" "$snapshot/$asset"
        done
    done
    printf '%s\n' "$snapshot"
)
```

## Denominator and identity review

Reconcile the independent program roster to the publication scope of each season's NCAA statistical counts. Use dated sport-specific classification for independents and transitions. Record reclassification and eligibility for championship play separately from division and countability. Keep a positively documented inactive or opted-out program in the roster audit and reconcile the absence of played contests. Leave any opponent lacking affirmative division evidence unknown.

Build the contest universe from the reviewed schedules of the verified Division I programs. Reconcile two schedule entries for Division I vs. Division I and one Division I schedule entry for a confirmed mixed-division game. Deduplicate by independently issued contest ID and review unresolved aliases and date disagreements. Include countable regular-season games, all conference tournaments and countable postseason events. Review each season's rules and all event totals before claiming completeness. Preserve candidate games with unresolved division or countability in the review ledger. Exclude exhibitions, scrimmages, games without a played final, and purely administrative results from the countable played denominator. Retain on-court scores and administrative dispositions separately. [Approved scope](GAME_ELIGIBILITY.md#matchup-and-competition-scope) · [NCAA countable opponents](https://s3.amazonaws.com/fs.ncaa.org/Docs/stats/ForSIDs/CountOppDefinition.pdf)

## Proposed qualification thresholds

Approve these thresholds before any empirical independent acceptance evaluation. Apply each floor to every season and class shown, using integer numerator and denominator counts. Report pooled rates alongside season rates. A zero denominator is inapplicable and needs supporting event or scope evidence. Use independent schedules for denominators and retain unmapped and missing CBBD contests in them. A candidate game mapping contributes coverage only after review.

| Measure | Proposed per-season floor | Rationale |
| --- | --- | --- |
| D-02 membership accounting | 100% of the independent Division I roster reconciled to reviewed season classifications and one CBBD ID or a documented inactive exception. Zero unresolved Division I reclassification or identity conflicts. | One missing active program can remove a whole schedule. Inactive exceptions require independent evidence of no countable played games. |
| D-02 contest-scope accounting | Review 100% of independently discovered played-contest candidates. Unresolved classification or countability at most 0.5% of those candidates. Zero unresolved cases admitted to any model population. | Keeps the potential loss visible even when the final countable denominator cannot classify a candidate. |
| D-01 schedule and final-score coverage | Division I vs. Division I at least 99.5% each for schedule presence and score agreement. Mixed division at least 98% each for the optional training comparison. | At 5,000 Division I games, 0.5% allows 25 missing. At 450 mixed games, 2% allows nine. Score agreement requires both participant IDs and both exact scores on a CBBD final. Require zero outstanding contradictions among admitted labels. |
| D-01 scoring and pace input coverage | Division I vs. Division I at least 99% with confirmed scores and usable paired possession estimates. Mixed division at least 95% for the optional comparison. | At 5,000 games, 1% allows 50 gaps. The provisional possession formula requires valid reciprocal team boxes with nonnegative FGA, FTA, ORB and TO and a positive estimate on each side. S01's provider-only baseline of 52,684 usable estimates for 52,756 provider finals supports testing that target. Independent missing games, missing team boxes, score conflicts and invalid fields all count as gaps. |
| D-02 reconstructed timing availability | At least 99% of countable Division I vs. Division I reference games have a matched usable score and documented completion or an eligible six-hour proxy. Mixed division requires 95% for the optional comparison. | Limits the historical label and history loss caused by unresolved timing. Report documented, proxied and unavailable counts and retained inputs under each approved delay separately. Strict verification requires exact-version evidence for every admitted input. |

For each season, report the same counts by program, conference or independent status, phase, and mixed-opponent status. Require review of any program with more than one missing score, any phase with coverage below the season floor, and concentrations of missing boxes or timing evidence. A qualifying season rate cannot resolve a concentrated gap by itself. Mixed-division thresholds govern only the optional training comparison. D-03 and D-04 still govern final model inputs and performance thresholds.

## Remediation and proposed dataset interface

Review unmapped contests against independent identity and date evidence. Escalate confirmed schedule or field gaps to the provider using aggregate counts and authorized identifiers. Prefer an independently licensed, reviewed supplement when a verified gap persists. Keep missing box inputs null and preserve exclusion reasons and source lineage. Hold out unknown membership, unverified countability and unreliable completion proxies under D-02. Preserve administrative outcomes and revisions in the audit ledger. Any changed source scope, alternative input policy or decision to proceed with proxy-only analysis needs owner approval.

Use the existing private normalized bundle schema as the substrate. The proposed frozen development interface would join reviewed team-season and contest evidence by explicit season and reviewed IDs. Keep the independently sourced contest ledger distinct from normalized CBBD game and team-game rows. Record eligibility, quality and availability separately. Require an explicit cutoff mode and exact input versions for modeling, with reconstructed times labeled as such. Freeze the approved join schema and verify its coverage with real approved inputs in S02.03. [Normalized bundle schema](DATA_PROCESSING.md#normalized-bundles)

For each private snapshot manifest, record:

- Source and origin, rights evidence and allowed uses, export query or asset URLs, retrieval UTC, version and artifact hashes, ending years, declared date convention and competition scope.
- Reviewed membership, contest ledger and crosswalk checksums, reviewer and review date, decision and evidence for ambiguous cases, field schema versions and completeness by season, division and phase.
- CBBD capture IDs and normalized bundle manifest hash, code commit, exact commands, decisions and threshold version, aggregate results and unresolved reasons.

Keep snapshots, manifests with private paths or IDs, crosswalks and row-level reports in restricted directories outside Git with owner-controlled access. Scope all development retrieval and readers to ending years 2017–2025. Publish public-safe aggregate evidence where the source grant permits it. Pin the manifest only after scope, rights, coverage and remediation are accepted. [Builder and offline comparison commands](DATA_SOURCES.md#build-a-private-reference-file)

## Kaggle 2025 supplementary audit

**Acquisition status.** Kaggle's official 2025 Data page lists CC BY 4.0. That license allows commercial copying and adaptation of licensed material subject to attribution. The 2025 Rules page and its alternate URL did not expose the full competition-specific terms in public review. Platform terms refer to competition-specific rules. The post-competition private-retention conditions, any limits on internal access, and the scope of the license for the actual files are therefore unverified. The 2025 files remain unacquired. Obtain the applicable 2025 terms or written confirmation from Kaggle or the rights holder for private retention and commercial validation. Preserve that evidence alongside the snapshot. [2025 data and license label](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/data) · [2025 rules](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/rules) · [Kaggle terms](https://www.kaggle.com/terms) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

| Coverage area | What the 2025 edition can establish |
| --- | --- |
| Membership | `MTeams.csv` and `MTeamSpellings.csv` provide competition identifiers, aliases and first/last listed Division I seasons. Team spans and appearances support identity review. Independents, inactive and reclassifying programs, gaps inside spans, and status changes require sport-specific external evidence. Omitted opponents remain unclassified. |
| Countability | Compact results support game and score identity for the supplied matchups. They carry no authoritative countability disposition for exhibitions, forfeits, vacaturs, cancellations or mixed-division games. A CBBD-only final between mapped teams is a review lead and may be out of Kaggle scope. |
| Regular season and conference tournaments | The regular compact file is the primary comparison input. It can include conference tournaments. For a separate conference-tournament coverage assessment, reconcile event membership using supplemental scope evidence. Check all nine years for actual row counts and date ranges. |
| NCAA tournament | A contemporary academic analysis reports that its copy of the 2025 edition contained historical NCAA tournament results through 2024. Kaggle's final leaderboard confirms scoring after the tournament but does not establish an update to the downloadable men's compact results. Check the exact snapshot against the official bracket including First Four. Expect no NCAA tournament in 2020. |
| Other postseason | The secondary compact file supports only the seasons and events present in that copy. The organizer says secondary results normally enter the following competition edition, so 2025 secondary postseason is a likely gap. Verify event counts and coverage against event records. |

[Compact result format and phases](https://www.kaggle.com/code/lucabasa/march-madness-model-validation-strategies/data) · [2025 snapshot described by UW–Madison, p. 3](https://pages.stat.wisc.edu/~jgillett/451/project/presentations/01.pdf#page=3) · [Kaggle 2025 leaderboard](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/leaderboard) · [Competition host's secondary-tournament update policy](https://www.kaggle.com/competitions/march-machine-learning-mania-2026/discussion/680419) · [NCAA championship history](https://www.ncaa.com/history/basketball-men/d1)

### Retrieval and reconciliation

After verifying rights and any required account authorization, use the official Kaggle CLI in a private directory outside Git. Keep the six named CSVs together in that directory. Record the retrieval date, competition edition and CLI version. The current file-level `--unzip` flag unwraps compressed responses. The reconciliation report hashes each CSV as read. [Official CLI](https://github.com/Kaggle/kaggle-cli/blob/main/docs/competitions.md)

```bash
(
    set -euo pipefail
    umask 077
    slug=march-machine-learning-mania-2025
    source_dir=$(mktemp -d "$HOME/kaggle-mmlm-2025.XXXXXX")
    for file in MTeams.csv MTeamSpellings.csv MSeasons.csv \
        MRegularSeasonCompactResults.csv MNCAATourneyCompactResults.csv \
        MSecondaryTourneyCompactResults.csv; do
        kaggle competitions download "$slug" -f "$file" -p "$source_dir" --unzip
        test -f "$source_dir/$file"
    done
    printf '%s\n' "$source_dir"
)
```

Run from the repository root with `source_dir` set to the verified snapshot directory and `audit_dir` set to a private directory outside Git and outside the read-only CBBD cache.

```bash
env -u CBBD_API_KEY python3 scripts/reconcile_kaggle_2025.py \
    --source-dir "$source_dir" --output "$audit_dir/kaggle-2025-review.json"
```

The report records input hashes, cache capture IDs, candidate IDs and per-season counts by result phase. Review candidate team matches against identity evidence, then rerun to a new output file with `--reviewed-teams /private/path/team-review.csv`. The exact header is `season,kaggle_team_id,cbbd_team_id`. Keep review evidence in the private snapshot manifest. Automatic name mappings require mutual uniqueness after normalization and use only the same season's CBBD team and schedule labels. Team candidates remain distinct from any reviewed mappings in every report.

Contest candidates use the two mapped teams and `DayZero + DayNum`. The comparison considers confirmed tip dates in UTC and the possible preceding US local date for tips before 10:00 UTC. It requires a unique pairing on both sides and compares scores by participant after pairing. Close rematches, duplicated source rows, unreliable dates and ambiguous identities require review. Missing Kaggle phases appear as zero source rows, with no presumption of full or empty real-world coverage. A score agreement with reviewed team IDs is a comparison result for a supplied row. Full D-01/D-02 qualification still requires the independent membership and countability review, verified season/event completeness and accepted thresholds. The Kaggle report cannot serve as the verified membership input to the independent reference builder.

## Proposed development-only S03 pathway

Ask the owner to authorize a bounded S03 development session with two explicit data profiles. Start with **synthetic development** for the dataset adapter, chronological splitter, pregame availability tests, feature builders and known-answer baseline tests. Keep synthetic examples and expected results deterministic. Add a **CBBD provider-proxy development** profile only if the owner approves empirical exploration and the S03 splits, baselines, metrics and cohort definition. Read pinned 2017–2025 normalized snapshots from the existing read-only cache, keep division and countability unknown, and preserve the reasons for exclusions, missing inputs and withheld fixtures. Record source capture versions and the chosen cutoff mode. Use eligible reconstructed timings with the approved reporting delays, and apply the existing strict evidence requirements to any prospective run.

Label every empirical table and artifact **provider-proxy development only**. Keep profiles, manifests and output paths explicit. Reports should identify denominator counts, missingness, temporal mode, exploratory selection and limits on generalization. Keep Kaggle data out of fitting and use it only for the approved supplementary audit if cleared. Prevent exploratory models, weights, thresholds and metrics from being accepted by release tooling. Keep all production evidence gates active. Require S02 qualification, a frozen S03 protocol, fresh qualified training and evaluation, and the separately authorized holdout procedure before release claims or deployment. [S03 and holdout gates](../plan.md#s03--chronological-experiment-harness-and-baseline)
