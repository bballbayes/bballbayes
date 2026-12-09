# Model card for bayes-component-calibration-v1

**Status · 2026-12-09 UTC.** Frozen development candidate implemented at `b941760`. The owner rejected promotion after S05.05 and archived this version as a reproducible research comparison. Use the frozen S04 champion and paired residual reference as the existing development controls. [Outer results](S05_OUTER_EVALUATION_RESULTS.md)

## Model and outputs

The forecast targets the joint law of the two teams' full-game integer scores, including overtime. It starts from the S04 forecasts of possessions and points per possession, with the S04 venue adjustment and cold-start policy. A matrix-normal coefficient posterior calibrates log possessions and both log rates jointly. The predictor uses standardized log pace, log total and signed log score ratio with an intercept, fixed zero-centered priors and a shared earlier residual covariance. Predictive uncertainty includes conditional game variation and calibration coefficient uncertainty. It conditions on the fitted S04 offsets and covariance estimate.

The model maps the joint predictive draw to nonnegative integer scores and resolves a tie by adding a point to one side with equal probability. It averages the two orientations at neutral or unknown venues, flagging unknown venues. Deterministic home and away means and direct win tails use the same joint law as the 32,768 seeded draws for interval and CRPS scoring. Missing positive components, unsupported numerical cases or values outside the packed artifact's representable range return unavailable with a reason. [Mathematical specification](S05_COMPONENT_CALIBRATION_SPEC.md)

## Inputs and evaluation

The model uses the provider-proxy development profile, meaning provider team lists and result evidence with independent Division I membership, countability and rights checks still pending. Historical component labels require a complete paired possession and score observation. A score-only target can receive a pregame forecast from the same law. Final score source and realized overtime are audit labels.

Covariance uses ending years 2019–2021. Coefficients and scalers use ending years 2022–2023 and freeze before July 2023. Both outer folds reuse those parameters. Three separate retrospective fits and forecast streams use the matching 12-, 24- or 48-hour S04 cutoff inputs. Evaluation covered all 11,490 eligible fixtures per mode across 2024 and 2025. Point loss was consistently worse than the S04 champion. Brier and log loss were consistently worse than the paired comparator, and the 80% margin interval overcovered. Score-only coverage was complete on nine fixtures per mode, a small diagnostic sample. [Preflight](S05_COMPONENT_CALIBRATION_RESULTS.md) · [Outer results and tests](S05_OUTER_EVALUATION_RESULTS.md)

## Intended use and limitations

The current model supports internal research on pregame basketball forecasting and uncertainty. The project intends eventual use in sports analytics, statistical journalism and coaching support, subject to independent qualification, prospective evidence, fresh evaluation and owner release approval. The intended-use safeguards govern publication. [Safeguards](../decisions.md#d-08--intended-use-and-publication-safeguards)

The possession label is a provisional box-score proxy. The Gaussian working law uses a fixed covariance per mode, treats game rows as independent for fitting, and does not explicitly model regulation and overtime. Strong overtime pace dispersion, cold-start dispersion and the heavier high-distance tail persist in the outer diagnostics. The regressed score means also increase total underprediction. The retrospective modes reconstruct availability and cannot establish contemporaneous issue dates or exact historical versions. Strict prospective results and end-year-2026 holdout results are unavailable for this model. [Data processing](DATA_PROCESSING.md) · [Validation limits](VALIDATION_SPEC.md)

## Owner disposition

Promotion rejected. The small margin MAE and CRPS gains did not offset point MAE deterioration in both seasons, event-score failure and margin overcoverage. The frozen evidence and controls are retained. Any successor informed by this comparison must document 2024–2025 exposure and earn fresh independent evidence. Successor testing and holdout access require separate authorization. [Owner decision](../decisions.md#d-03-through-d-06--open-design-and-release-decisions)
