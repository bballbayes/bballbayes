# BBallBayes Product Requirements Document

**Predict. Update. Validate.**

**Status** — Draft for review. BBallBayes is under development.

## Product Goal and MVP Scope

BBallBayes will provide explainable, statistically rigorous basketball analytics and probabilistic forecasting. The MVP covers pregame forecasts for NCAA Division I men's basketball. It includes a public website, a web application, and native iOS and Android applications. All four clients will use one shared prediction engine.

The MVP is pregame forecasting. The [technical roadmap](../plan.md#technical-roadmap-and-feasibility) describes separately gated research extensions. The [intended-use safeguards](../decisions.md#d-08--intended-use-and-publication-safeguards) apply across all products.

Each requirement below has an acceptance check. References to open decisions (`D-xx`) identify values or policies that must be agreed and recorded before the affected acceptance check can pass.

## Functional Requirements

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| FR-01 | Automatically backfill historical statistics and refresh current statistics from approved sources. Track each record version's source, event timestamp (when the event occurred), verified source availability timestamp (when the version became available, if established), and ingestion timestamp (when BBallBayes first stored the version). Record any evidence that establishes availability by a known time. Flag unknown source availability and keep reconstructed eligibility times in separate fields. | Run a backfill and a scheduled refresh against fixtures with distinct event, source availability, and ingestion times, including a version with unknown source availability. Verify that retries preserve version and timestamp history, corrections have their own versions, and a reconstructed time leaves the verified timestamp unset. Surface missing or invalid records, unknown availability, and source failures. Check coverage and cadence against D-01 and D-02. |
| FR-02 | Calculate opponent-adjusted team ratings independently from approved source statistics. | Recompute fixture ratings from source statistics and versioned inputs without importing third-party ratings. With a team's own fixture results fixed, changing opponent strength changes its adjusted rating in the direction specified by the documented model. |
| FR-03 | Publish a pregame score for each team, a signed margin, and a game total for eligible matchups. | For each eligible test matchup with sufficient data, publish all four point estimates by the approved pregame deadline. Under the documented sign and rounding rules, margin equals the difference between team scores and total equals their sum. A fixture that cannot be forecast returns an explicit status. Eligibility and timing rules come from D-02. |
| FR-04 | Publish probabilistic forecasts and predictive uncertainty alongside point estimates. Explain what the probabilities and intervals represent. | For every published forecast in the test set, return outcome probabilities and the approved predictive intervals under D-03. Verify probabilities are in `[0, 1]`, exhaustive outcomes sum to 1 within the agreed tolerance, and interval bounds are ordered. Report held-out calibration and empirical interval coverage under D-04. |
| FR-05 | Support reproducible retrospective and strictly verified prospective backtesting under the protocols below. Use chronological training, tuning, and out-of-sample evaluation. | Reproduce each mode's results from the same versioned inputs, code, configuration, and seed where applicable. Compare results within the D-04 tolerance. Report the modes separately, with evaluation dates, eligible game counts, exclusions, baselines, and metrics. Report retrospective sensitivity at 12, 24, and 48 hours and disclose historical revision uncertainty. Apply the D-04 release thresholds to the designated mode. |
| FR-06 | Provide a public website, web application, and native iOS and Android applications that display pregame forecasts. | On each of the four surfaces, open the same eligible matchup and verify the forecast version, scores, margin, total, and uncertainty match the shared API response. Verify an unavailable forecast is clearly labeled on all four surfaces. D-05 defines supported environments and access requirements. |
| FR-07 | Provide a defined interface for checking access rights. | An architecture review and contract test demonstrate that the same sample feature can be allowed or denied through the access interface without modifying the prediction engine or duplicating access rules across clients. |

## Nonfunctional Requirements

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| NFR-01 | Prevent target leakage, fabricated statistics, and retroactive changes to published forecasts. Enforce each mode's cutoff rules to control look-ahead bias. Never represent reconstructed availability as verified availability. | Verify that both modes exclude versions known to be available only after the cutoff and that target-derived inputs are rejected. With a prior game ending 18 hours before the cutoff and no availability evidence, verify the retrospective 12-hour run admits the record, the 24- and 48-hour runs exclude it, and the prospective run excludes it. With an eligible version captured by the cutoff and a correction captured later, verify that prospective evaluation uses the earlier version and preserves the original forecast. Verify that missing values remain distinguishable from observations. |
| NFR-02 | Model possessions separately from scoring efficiency. Use reproducible statistical models and exclude LLM-generated predictions from the production engine. | Review the production forecast path and model documentation. Trace a fixture forecast through distinct possession and scoring-efficiency components with versioned inputs, documented assumptions, and an explanation of how the components produce the score forecast. Verify the production path has no LLM prediction dependency. |
| NFR-03 | Use a modular, API-first architecture with one shared prediction engine. Prefer free and open-source dependencies and document architectural and mathematical decisions. | Contract tests verify all four clients use the same versioned prediction API. Architecture review confirms that model logic lives in the shared engine. The dependency inventory records licenses and the rationale for any proprietary dependency. Decision records cover the API boundary and model design. |
| NFR-04 | Sandbox ingestion and execution, apply least privilege, and manage credentials securely. Treat external data and instructions as untrusted. | Verify that a malformed feed is rejected or quarantined and that embedded instructions cannot initiate actions. Exercise one unauthorized operation per service role and verify denial. Repository and configuration review finds zero committed credentials or personal information. |
| NFR-05 | Verify data licensing and redistribution rights before importing or publishing third-party data. | Review the data inventory and publication paths. Every consumed source has documented permission for its intended use, every redistributed dataset has documented redistribution rights, and no unauthorized datasets are committed. |
| NFR-06 | Meet agreed operational and client usability targets. | Run release checks against the load, availability, supported environments, and accessibility targets recorded under D-05 and D-06. Retain measured results and pass every agreed threshold before marking this requirement complete. |

## Backtesting Protocols

- **Retrospective backtesting** reconstructs eligibility when point-in-time records are unavailable. For prior-game statistics, use the approved **24-hour reporting delay** measured from documented game completion or the D-02 completion proxy when eligible. Include reconstructed inputs only when the estimated eligibility time is at or before the cutoff and no evidence places that version after the cutoff. Repeat the analysis at **12, 24, and 48 hours** with the same model specification, training protocol, and evaluation window. Report sample sizes and metrics for each delay and disclose that historical values may include revisions whose original content or publication time cannot be recovered. A reporting delay does not resolve that uncertainty. [Completion and cutoff rules](GAME_ELIGIBILITY.md#pregame-cutoff-and-historical-availability)
- **Strictly verified prospective backtesting** evaluates forecasts frozen at their original pregame cutoffs. Require contemporaneous evidence that each exact input version was available by the cutoff, such as a timestamped capture of that version. Preserve the event, source availability, and ingestion records and the forecast's input manifest. A capture establishes availability by its capture time. Exclude versions without evidence by the cutoff, and preserve earlier versions and forecasts when corrections arrive.

## Scope Exclusions

| ID | Exclusion |
| --- | --- |
| EX-01 | Live-game Bayesian updating and in-game forecasts are post-MVP. |
| EX-02 | Forecasts for leagues or competitions outside the approved NCAA Division I men's basketball coverage are outside MVP scope. |
| EX-03 | Paid access, checkout, and billing are outside MVP scope. The MVP includes the architectural support in FR-07. |

## Open Decisions

| ID | Decision needed | Affected requirements |
| --- | --- | --- |
| D-01 | CBBD is provisionally approved as the primary provider. Per-season qualification thresholds are approved. Independent coverage, rights and remediation remain open. The bounded provider-proxy profile can support exploratory development under S03. Production release requires independent qualification. [Decision record](../decisions.md#d-01--data-source-and-independent-qualification) | FR-01, FR-02, FR-05, NFR-05 |
| D-02 | Approved policy limits MVP publication to verified Division I vs. Division I and sets forecast timing, retrospective completion proxy, refresh budget, and schedule and correction handling. Membership and countability verification are pending. Countable mixed-division games are candidates for a development training comparison before any production use. [Approved policy and remaining work](GAME_ELIGIBILITY.md) | FR-01, FR-03, FR-05, NFR-01 |
| D-03 | Choose the forecast model and public probability outputs, interval levels, and numerical tolerances. | FR-02, FR-04, NFR-02 |
| D-04 | The validation protocol and statistical gates are owner-approved. Before a separately authorized holdout run, freeze the qualified candidate and designate which mode supplies each piece of release evidence. [Validation protocol](VALIDATION_SPEC.md) | FR-04, FR-05 |
| D-05 | Define each surface's role, domain mapping, sign-in policy, supported browsers and OS versions, and accessibility target. | FR-06, FR-07, NFR-06 |
| D-06 | Set the load profile, response-time and availability targets, and hosting and distribution plans. | FR-06, NFR-06 |

## MVP Release Gate

Pass each functional and nonfunctional acceptance check and record the evidence by requirement ID. Independent data qualification and fresh evaluation on qualified data are mandatory. Resolve the decisions that affect release and document known limitations. Obtain explicit authorization before deployment or paid-service provisioning.
