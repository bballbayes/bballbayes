# S05 reference inference preflight

**2026-12-09 UTC · S05.01 partial checkpoint.** The predictive primitives and conditional reference inference kernel passed their targeted checks. The measured cost of repeating that inference over the full modular posterior and frozen chronology requires an owner decision before replay. No candidate advanced through S05.01. [Approved design](S05_PROBABILISTIC_DESIGN.md) · [Decision register](../decisions.md)

## Reference compute and replay cost

| Host capability | Verified observation |
| --- | --- |
| CPU and memory | Intel Core i7-1165G7, 4 physical cores, 8 logical CPUs, x86-64. 62.6 GiB RAM, about 43.6 GiB available at inspection. |
| NVIDIA | GeForce GTX 1650 Ti, compute capability 7.5, 4,096 MiB device memory, loaded driver 580.178.04. Host access was required because the sandbox excluded the device nodes. |
| Toolchain | Linux 7.1.1, GCC 11.4.0, CPython 3.10, CUDA toolkit 11.5.119, Julia 1.12.6. Used the installed tools without changing packages. |

The reference compute probe runs four seeded HMC chains on the approved no-tie conditional likelihood at a fixed representative prefix draw. It keeps the latent pace-conditioned efficiency shocks as posterior variables. The early and late four-worker timings used pinned ending-year 2023 histories. Each chain used 600 warmup and 1,200 retained draws for the main panels. The late 5,000-game drift fit had 11,091 coordinates, used 86.39 CPU-seconds and took 22.95 wall-seconds. The early 320-game fit used 6.13 CPU-seconds and took 1.72 wall-seconds. The late default drift probe's monitored rank R-hat was at most 1.0073, minimum bulk ESS was 553, minimum tail ESS was 1,063 and there were zero divergences. These checks cover monitored quantities conditional on one prefix draw. They do not establish convergence of the full fold-prefix posterior or the modular mixture.

A matched 2,500-game four-chain run took 15.71 seconds with one worker and 5.97 seconds with four workers. Chain diagnostics and evaluation counts were identical. Observed CPU time was 15.67 and 21.59 seconds respectively. The aggregate speedup was about 2.6×, with worker memory peaking at about 207 MiB across the measured conditional runs.

The CUDA test used 1,048,576 independent intensity pairs, five runs and float64 arithmetic. CPU time averaged 82.50 ms per batch. The GPU kernel took 11.01 ms, or 32.14 ms with transfers of 41,943,040 bytes. Context creation and allocation took 270.86 ms. The largest scaled numerical difference was 1.18e-16. This measures a count kernel, not GPU HMC. Julia's independent implementation took 89.39 ms for the first measured call and 78.72 ms for warm batches of the same size on typical rates. Three sampled Julia values matched the native reference within 1e-13. The hardware results support keeping the compiled CPU reference. They do not demonstrate a Julia or GPU performance gain for the entire posterior replay.

| Timing mode, both outer seasons | Distinct nonempty updated histories | Estimated CPU hours per prefix draw | Estimated wall hours per prefix draw |
| --- | ---: | ---: | ---: |
| 12 h | 1,062 | 14.80 | 3.94 |
| 24 h | 733 | 10.10 | 2.69 |
| 48 h | 817 | 11.27 | 3.00 |
| Total | 2,612 | 36.16 | 9.64 |

The workload count comes from frozen S04 cutoff manifests after reuse of identical histories within each capture regime. The estimate scales the measured cold conditional timings with eligible game count and extrapolates near the panel boundaries. It excludes fitting each prefix, fitting the fixed-anchor comparison, producing draws, scoring and archive I/O. At that rate 32 prefix draws take about 13 host-days and 400 take about 161 host-days. Those are cost scenarios. A sufficient prefix mixture still requires validation. Parallel workers and the faster standalone GPU kernel do not establish an end-to-end remedy. The approved design requires converged conditional posteriors and a precise posterior mixture under all frozen timing modes. The supported next choices are a separately authorized approximation study against exact conditional panels or a separately resourced reference replay.

## Identifiability and count diagnostics

Singular values were calculated directly in an orthonormal, sum-to-zero team gauge for the two predictor blocks. The efficiency design includes venue and the representative pace innovation as separate columns. The table standardizes columns to unit norm for collinearity checks and reports energy-entropy effective rank. The archive also includes the unscaled spectra and numerical rank tolerances. This is a design diagnostic and does not include likelihood curvature or prior precision.

| Earlier paired games | Anchor | Pace rank, effective rank | Efficiency rank, effective rank | Condition number, pace / efficiency |
| ---: | --- | --- | --- | --- |
| 320 | Drift | 317/363, 243.8 | 635/727, 486.2 | ∞ / ∞ |
| 320 | Fixed | 317/362, 244.5 | 635/726, 487.2 | ∞ / ∞ |
| 5,000 | Drift | 363/363, 354.7 | 727/727, 707.3 | 1.63 / 3.45 |
| 5,000 | Fixed | 362/362, 353.7 | 726/726, 706.3 | 1.63 / 3.44 |

At 320 games the condition numbers on the nonzero singular subspaces were 91.77 and 160.17 for drift and 88.01 and 155.38 for fixed anchors. For scale comparison, the unscaled late drift condition numbers were 33.97 and 48.29. Early contrasts therefore rely on partial pooling even when their posterior is proper. In the monitored late drift posterior, the largest absolute correlation was 0.134 between the two league deviation coordinates, with negative sign. Global scale, slope, venue and retention correlations remain outside this fixed-prefix fit.

Doubling conditional team and league prior scales slowed mixing at the same late cutoff. Extending to 1,200 warmup and 3,600 retained draws per chain used 224.86 CPU-seconds and still had a maximum R-hat of 1.0137 and minimum bulk ESS of 367. The wider-prior probe did not meet the approved gates. The prior-scale and offseason-retention choices remain initial modeling assumptions. A converged sensitivity study over the full hierarchy is pending.

A separate fixed-prefix probe kept the first 5,000 eligible 2023 results fixed and used 24 subsequent fixtures for matched score-law diagnostics. The only modeled difference between the two primary fits was whether the current-season league states could move. They used 1,200 predictive draws per target for this diagnostic. Neither variant was scored under D-04.

| Conditional probe | Margin MAE | Total MAE | Total bias | Mean squared error divided by predictive variance, margin / total | Central 95% coverage, margin / total |
| --- | ---: | ---: | ---: | --- | --- |
| Drift | 11.45 | 10.53 | +3.43 | 0.95 / 0.56 | 21/24 / 23/24 |
| Fixed anchors | 11.42 | 11.62 | +5.59 | 0.92 / 0.62 | 21/24 / 23/24 |

The observed total errors were small relative to predicted total variance in this panel, while each margin tail missed three of 24 outcomes. This does not identify whether the count component or latent dispersion is responsible. The covariance check used actual pace only for a retrospective discrepancy. For drift, observed residual rate correlation was −0.037, within the replicated 90% range [−0.286, 0.409]. The small sample is compatible with the fitted restriction and cannot establish the sign of latent efficiency correlation. Neither tail calibration nor the nonnegative restriction is accepted on this evidence.

## Bias and precision evidence

The 24-hour residual pilot used a bank of 20,342 chronological S04 errors from ending years 2019–2022. A spread-out earlier-2023 panel of 25 forecasts stored the frozen S04 point pair separately from the residual distribution mean. The paired reference raised mean totals by 0.027 points on this panel. Its predictive score covariance averaged 39.55 points², versus 0.01 for the independently resampled diagnostic. This is a dependence check on the reference and supplies no outer calibration claim.

On 5,713 paired ending-year 2023 labels, the additive champion had +1.526 points of total bias. The table splits the ridge-1 benchmark's component errors into anchor and remainder terms, then adds a matched ridge-4 minus ridge-1 score contrast. The ridge term compares two fitted procedures. It is not a causal attribution or an estimate of what the Bayesian hierarchy would do. The near-zero closure verifies the accounting identity.

| Total bias contribution | Points |
| --- | ---: |
| Pace anchor drift | +2.226 |
| Efficiency anchor drift | −0.778 |
| Remaining pace error | −0.029 |
| Remaining efficiency error | +0.062 |
| Centered pace–rate residual covariance contribution | +0.080 |
| Mean residual product contribution | +0.011 |
| Matched ridge contrast | −0.047 |
| Remaining numerical closure | <0.001 |

On the fixed-state synthetic precision panel, 2,048 draws failed in every scenario. The first tested counts meeting the score-mean, win-probability, and interval endpoint precision checks were 8,192 for the favorite and 16,384 for the balanced and wider scenarios. The checks compared independent streams and doubled batches. At 16,384 draws the largest win-probability MCSE across the panel was 0.0018, the largest score-mean MCSE was 0.0834 points and interval endpoint changes were at most one point. These tests exclude full fold-prefix and state mixing error. The target draw count for a complete Bayesian replay is still unverified.

## Verification and remaining gate

Eight targeted S05 tests checked score support, neutral symmetry, reproducible draws, distinct point and distribution artifacts, exact marginal probabilities, numerical gradients, rank diagnostics, bias closure and rejection of protected input years. Nine frozen evaluator tests and all 95 offline regression tests passed. The frozen configuration and source code matched the S03/S04 checkpoint. S05 used synthetic inputs, the pinned earlier S04 forecasts and histories, and 2024/2025 cutoff schedules for workload sizing. It did not fit or score an outer S05 candidate. Ending year 2026 stayed protected. All 15 entries in the durable private pilot archive passed checksum verification. The archive manifest SHA-256 is `b9aaf11d4afbfc71569c4649f1e695025fc81fafda072538c6725dbfcf0f8e7d`. S05.01 remains open and S05.02–S05.03 depend on it. [Reproduction commands](../README.md#s05-probabilistic-preflight)
