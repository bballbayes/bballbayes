# S05 Bayesian component calibration specification

**2026-12-09 UTC · S05.03 · D-03 proposal for owner mathematical review.** Proposed candidate ID `bayes-component-calibration-v1`. This model calibrates the frozen S04 pregame pace and efficiency components. It uses a working Gaussian likelihood on transformed outcomes and an exact conjugate coefficient posterior conditional on a fixed covariance estimate. The compiled float64 HMC implementation remains the high-fidelity research reference for the approved hierarchical model. The calibration has a different likelihood. [Revised pathway](S05_REVISED_PATHWAY.md) · [Hierarchical design](S05_PROBABILISTIC_DESIGN.md)

## 1. Outcomes, offsets and design

At the existing cutoff 60 minutes before tip, read the unchanged champion's positive, finite full-game possessions forecast $P^*$ and its two positive, finite points-per-possession forecasts $q_H^*,q_A^*$ in home and away order. These rates already include the locked S04 venue effect. Set $s_j^*=P^*q_j^*$ and use the S04 components as issued by the mode-matched chronological replay. Compute sums and log ratios stably from the log components when needed. The target is the joint pair of nonnegative integer full-game scores, including any overtime, with a winner.

For each eligible paired historical occurrence with DATA-01 full-game possessions $P>0$ and full-game scores $(Y_H,Y_A)$, define

$$
z=\left(\log(P/P^*),\;\log[(Y_H+1/2)/(Pq_H^*)],\;\log[(Y_A+1/2)/(Pq_A^*)]\right)^\top .
$$

Use the following fixed four-column design. Standardize each nonconstant raw feature using its arithmetic mean and population SD on complete coefficient-training rows in that mode, in their original orientation. Pin the constants. A column with SD at most $10^{-8}$ is identically zero in fit and prediction. Use the same constants when swapping sides. Keep supported extrapolations and report the largest absolute standardized feature and leverage $x^\top Vx$. The input features are entirely pregame.

| Column | Raw feature | Prior variance multiplier |
| --- | --- | --- |
| Intercept | 1, unscaled | $1/16$ |
| Pace | $\log P^*$ | $1/64$ |
| Total | $\log(s_H^*+s_A^*)$ | $1/64$ |
| Relative strength | $\log(s_H^*/s_A^*)$ | $1/64$ |

Use equal weight per occurrence. The two common scale predictors and signed relative-strength predictor are predeclared. Use venue, history and box-source slices for diagnostics, with the S04 venue and cold-start policies supplying the offsets. The likelihood is on the transformed observed proxy responses. Rounding and tie allocation below define the predictive score law. Full-game pace is continuous in this model and its uncertainty is conditional on the provisional possession measurement convention. [S04 components](MODEL_SPEC.md#2-simultaneous-ratings-and-matchup-means) · [Possessions](DATA_PROCESSING.md#possessions-and-overtime)

## 2. Chronology and missing inputs

Use pinned synthetic and provider-proxy development profiles. Make one independent covariance and coefficient fit per retrospective 12-, 24- and 48-hour mode. Use the same locked S04 recipe in all modes. For each training occurrence, use only the forecast components from its own cutoff, with chronological upstream anchors, histories and revision policy. Match prediction and label to occurrence, timing mode and source lineage. Each response uses the valid score and paired possession versions eligible at the respective block-close instant under the mode, including the requirement that their occurrence has finished. Collapse to one complete row per occurrence. Pin source versions, forecast/input hashes, block assignment, completeness and block-close eligibility. Record any reconstructed first-capture or revision limitations.

| Purpose | Ending years | Block close or freeze, UTC |
| --- | --- | --- |
| Estimate covariance | 2019–2021 | Strictly before July 1, 2021, 00:00 |
| Estimate scalers and coefficients | 2022–2023 | Strictly before July 1, 2023, 00:00 |
| Draw sizing and development preflight | 2023 | Use separate coefficients and scalers fit to 2022 only, with versions eligible strictly before July 1, 2022, 00:00. Reuse the earlier covariance. |
| Later outer development comparison, if separately authorized | 2024 and 2025 | Reuse the calibration frozen July 1, 2023 for both folds. Upstream S04 forecasts follow the expanding D-04 folds and its locked cutoff updates. |

Ending years 2017–2018 can supply upstream S04 history. After calibration freezes, eligible in-season and intervening-season evidence flows only into the existing S04 forecast path subject to its own protocol. Keep outcome artifacts and forecasting inputs separate. The 2023 preflight sizes numerical and compute work and diagnoses model assumptions. The locked S04 recipe used earlier seasons through 2023 for selection. The 2024 and 2025 evidence is already development exposure. Any subsequent changes need a version and owner review, and independent claims require fresh qualified evidence. Ending year 2026 stays protected. Verified mode requires eligible contemporaneous training and target input versions and original as-issued forecasts for prospective scoring. A missing strict fit or missing original issue evidence leaves the strict forecast unavailable, with the full denominator retained. [Availability](GAME_ELIGIBILITY.md#pregame-cutoff-and-historical-availability) · [Frozen evaluation](VALIDATION_SPEC.md)

A played score-only game remains an eligible scoring target with the identical pregame law when cutoff inputs suffice. The target's paired-box status has no forecast path. In history, absent or invalid paired possessions or scores exclude the complete component response. Honor the locked S04 fallback for sparse or zero team history and its quality flags. For an unknown venue use the symmetric law in Section 4 with S04's zero venue adjustment and flag the venue as unknown. When occurrence or timing evidence, a positive component, the fit, or numerical precision is unavailable, return a missing candidate with a specific reason. The S04 point and the frozen paired benchmark may still be reported independently under their own IDs. Record total eligible, issued and missing counts per mode, season, score-only and paired slice, with fit-block eligibility and exclusions reported separately from forecast coverage.

## 3. Covariance and coefficient posterior

On the covariance block of $n_c$ complete rows, subtract its three-vector sample mean and compute the unbiased sample covariance $S$ with divisor $n_c-1$. Set

$$
d=\operatorname{tr}(S)/3,\qquad
\Sigma=0.9S+0.1\operatorname{diag}(S)+10^{-6}dI_3 .
$$

This shrinks correlations toward zero while retaining differing component scales and signed associations. Centering estimates global dispersion, which can absorb some variation in conditional means. Freeze the estimate for the corresponding mode. Require at least 100 complete rows in each fitting block, finite positive $d$ and successful Cholesky; flag an unavailable fit on failure. The ridge is on the log-residual variance scale. Report block counts, component SDs, shrinkage target and floor, raw and shrunk correlations, eigenvalues and condition numbers. Report the singular values and effective rank of the design using a relative singular-value threshold of $10^{-10}$.

In the coefficient block let $X$ have design rows $x_i^\top$, and $Z$ have response rows $z_i^\top$. Condition on the upstream forecasts and $\Sigma$. The working likelihood treats game rows as independent with $z_i\mid B\sim N_3(B^\top x_i,\Sigma)$. Use a proper matrix-normal prior $B\sim MN_{4,3}(0,V_0,\Sigma)$, where $V_0=\operatorname{diag}(1/16,1/64,1/64,1/64)$. This gives prior SDs of one quarter of a residual SD for the intercept and one eighth per one standardized unit for each slope, with respective prior precisions equivalent to 16 and 64 units of Gram-matrix information. Use Cholesky solves for the posterior.

$$
A=V_0^{-1}+X^\top X,\quad V=A^{-1},\quad AM=X^\top Z,\quad
B\mid X,Z,\Sigma\sim MN(M,V,\Sigma).
$$

For a target, $z\mid x,X,Z,\Sigma\sim N_3(\mu,C)$ with $\mu=M^\top x$ and $C=(1+x^\top Vx)\Sigma$. Compute the scalar leverage by solving with $A$. The unit term accounts for game variation and the leverage term for coefficient uncertainty. The posterior conditions on the covariance estimate and S04 fitted values. Repeated teams and schedule dependence limit the interpretation of the row-independent likelihood and its coefficient uncertainty. The D-04 chronological paired bootstrap for comparative loss remains as written.

**Heteroskedasticity diagnostics.** On the chronological 2023 preflight, standardize complete component residuals by whitening $z-\mu$ with the lower Cholesky factor of $C$ in each observed orientation. Use this oriented Gaussian for residual diagnostics and the final symmetrized law for scoring. Report residual means, second moments, SDs and correlations, the 50th, 90th and 99th percentiles of squared Mahalanobis distance against $\chi^2_3$, and marginal QQ diagnostics. Form ascending within-mode quartiles of cutoff-predicted pace, total and absolute score margin $|s_H^*-s_A^*|$ by linear-interpolated 25th, 50th and 75th percentiles of the eligible forecast values, with equal values placed in the lower bin at each boundary. Also report known-home, neutral and unknown venue, cold start (either side has zero eligible same-season paired games at cutoff) versus other, and realized overtime when verified. Keep scoring-only status and duration out of the fit and feature design. For groups of at least 50 complete paired rows flag any whitened component second moment outside $[0.75,1.25]$ or absolute off-diagonal sample correlation above 0.15. Report sparse groups and the score residual and interval coverage comparisons for paired and score-only targets independently of component diagnostics. These flags route to owner review with counts and magnitudes. They confer no permission to fit a variable covariance or select features, priors or groups from outer results.

## 4. Predictive law on integer scores

For each oriented Gaussian component draw, define full-game possessions $P=P^*e^{z_P}$ and rates $q_j=q_j^*e^{z_j}$. Set

$$
W_j=\log s_j^*+z_P+z_j,\quad
L=\begin{pmatrix}1&1&0\\1&0&1\end{pmatrix},\quad
W\sim N_2(\log s^*+L\mu,LCL^\top).
$$

The preliminary integer scores are $K_j=\lfloor e^{W_j}\rfloor$. This is nearest-integer half-up rounding of $e^{W_j}-1/2$ and gives zero below one on the shifted scale. Write $a_0=-\infty$ and $a_k=\log k$ for $k\ge1$. The cell $R_{ij}=\Pr(a_i\le W_H<a_{i+1},\ a_j\le W_A<a_{j+1})$ is the preliminary score-pair probability. Keep unequal pairs. For each tie $(k,k)$ assign probability $1/2$ to adding one home point and $1/2$ to adding one away point, independently of the component draw. Explicitly,

$$
\Pr(Y_H=i,Y_A=j)=
\begin{cases}
0 & i=j,\\
R_{ij}+R_{jj}/2 & i=j+1,\\
R_{ij}+R_{ii}/2 & j=i+1,\\
R_{ij} & |i-j|>1 .
\end{cases}
$$

This preserves total probability and gives both win events positive mass for positive definite $LCL^\top$. Exponentials of Gaussians have finite polynomial moments, and each integer score is bounded above by $e^{W_j}+1$. Predictive score means are $E[K_j]+\Pr(K_H=K_A)/2$. The reported margin and total means are their difference and sum. Use joint score draws after the tie rule for D-04 intervals and CRPS, with margin and total calculated from each same draw.

For a known home venue use its oriented law. For a neutral or unknown venue let $F(P^*,q_H^*,q_A^*)$ denote the post-tie law in the given orientation and $T$ the side-swap operator. Use
$\tfrac12F(P^*,q_H^*,q_A^*)+\tfrac12 T F(P^*,q_A^*,q_H^*)$.
The offsets for this blend have the S04 zero venue adjustment. This construction commutes with relabeling: reversing the input swaps the complete score law, score means and win probabilities, preserves the total law and reverses the signed margin. Equal offsets on a neutral court give win probabilities of one half. For joint simulation choose the mixture branch with a fair coin, then draw the corresponding three-component Gaussian and apply the map, including the swap-back. Training uses one observation per occurrence.

## 5. Numerical acceptance before outer replay

Use float64 Cholesky and deterministic integration of conditional normal probabilities. Write $T_0=\sum_k R_{kk}$. For each side $j$ and opponent $o$, integrate over $W_o$ intervals $[a_k,a_{k+1})$ using the marginal density of $W_o$ and the conditional normal probability

$$
\Pr(W_j\ge a_{k+1}\mid W_o)+\tfrac12\Pr(a_k\le W_j<a_{k+1}\mid W_o).
$$

Compute both tails directly by exchanging roles and using stable normal log-CDF, log-survival, and log-differences. Accumulate in the log domain as needed and combine mixture terms there. Compute tie mass by summing the interval term without the half factor. Compute $E[K_j]=\sum_{k\ge1}\Pr(W_j\ge a_k)$ from the marginal. For conditional integrations, use adaptive one-dimensional quadrature, refine around the conditional transition at each bin boundary, and integrate standardized marginal normals. An omitted portion of the conditioning domain contributes at most its marginal mass to either win or tie sum. Bound the omitted mean beyond index $K$ by the lognormal truncated first moment $e^{m+v/2}\bar\Phi((\log(K+1)-m-v)/\sqrt v)$ for marginal $N(m,v)$. Expand cutoffs and tighten quadrature until the estimated integration error and analytic omitted bounds sum to at most one quarter of the respective acceptance tolerances below, including the tie contribution to each score mean. Keep unbounded model support, and surface unresolvable numerical cases as unavailable.

| Check | Proposed acceptance |
| --- | --- |
| Reference agreement | Compare each win probability and tie mass with independently summed high-precision bivariate rectangle probabilities using at least 50 decimal digits and tighter omitted-mass bounds. Require absolute error $\le10^{-10}$. For any probability below $10^{-4}$ additionally require absolute log-probability error $\le10^{-6}$, including analytic omitted mass relative to the small tail in the error budget. Require both log win tails to be finite and the probability sum within $10^{-10}$ of one. |
| Score means | Independently sum high-precision marginal survival terms and tie cells. Require each side's mean within $10^{-6}$ points and exact sum/difference construction for total and margin at working precision. Verify simulated means against the reference within five Monte Carlo standard errors plus deterministic tolerance on pinned ordinary panels. |
| Known-answer and stress fixtures | Cover a hand-solvable conjugate posterior, diagonal bivariate covariance with product rectangle masses, equal neutral rates, unequal swapped neutral rates, known venue and unknown venue, zero observed score, mass near zero and near integer boundaries, ties including $(0,0)$, strong positive and negative log-score correlations (at least $\pm0.999$), and directly computed win tails of order $10^{-4}$, $10^{-12}$ and $10^{-30}$ in both orientations. Exercise delayed paired boxes, zero-history and score-only forecasts, identical forecasts with target score/pace labels removed, missing fit/input status, and revision/cutoff rejection. |
| D-04 export | Preserve both directly integrated log win probabilities in the candidate artifact. Pass the home probability unchanged at numeric precision to the frozen evaluator. Before joining outcomes, audit both event probabilities derived by its home/complement interface against the direct values. Require finite log probabilities and absolute log-probability discrepancy $\le10^{-6}$ for every scored forecast. An export that fails this comparison blocks acceptance under the frozen evaluator. Extreme synthetic tails that are below complement resolution test the native law and demonstrate this export limitation separately. Probability clipping, row removal, and an evaluator change are outside this proposal. |
| Draw precision | Use 24 evenly spaced 2023 issued targets per mode, ordered by UTC tip and occurrence ID (zero-based indices $\lfloor j(N-1)/23\rfloor$ for $j=0,\dots,23$), plus the ordinary synthetic known-answer cases. A mode with fewer than 24 issued targets cannot pass this panel. Try 2,048, 4,096, 8,192, 16,384 and 32,768 draws. Lock the smallest count whose 80% and 95% endpoints for the four score transforms differ by at most one point from both its doubled prefix and an independent replicate at that count, across the panel. Use the frozen evaluator's linear-interpolated quantiles and CRPS. Record CRPS variation under the same checks. Failure at all counts blocks outer replay. |

Use the frozen paired replay's seed derivation with this candidate ID and `pilot-A`, `pilot-B` and `outer` stream labels. Pin the generator, normal transform and version, compiler/runtime, sample size and full input and output digests. Require identical integer draws on a repeat of the same pinned runtime and independence from fixture order and worker scheduling. Compare simulation and deterministic win summaries within five Monte Carlo standard errors plus deterministic tolerance on the ordinary panels. No simulation-based win estimator replaces the deterministic tails. [Seeding precedent](S05_RESIDUAL_PROTOCOL.md#inputs-and-precision)

## 6. Cost and benchmark acceptance

For $n$ coefficient rows, design width $p=4$, and fixed response dimension three, fitting costs $O(np^2+p^3)$ with $O(p^2)$ working statistics after scaling, excluding source replay. The covariance pass is $O(n_c)$ with constant state. Forecast setup costs $O(p^2)$ per orientation, and neutral or unknown venue has two orientations. For $K$ evaluated score bins, $Q$ conditional quadrature nodes across both tails and tie calculations, and $m$ draws, forecast work after setup is $O(K+Q+m)$ per fixture. Stream draws and accumulate artifact output by fixture. Standard draw scoring costs $O(m\log m)$ per fixture for sorting and $O(m)$ scratch space. Report actual bin and node counts, including tail outliers. Keep upstream fit/replay, integration, simulation, serialization and frozen scoring timings individually visible.

Benchmark a CPU-only float64 path on personal hardware. Use synthetic profiles and the permitted 2023 preflight workload after approval. Pin workload size, orientation mix, tails, draw count and IO format, toolchain, hardware, precision, worker count and seeds. Run one warmup followed by three measured single-worker and up-to-four-worker runs with the same inputs. Report cold setup separately, per-stage wall/CPU time, throughput, median and maximum run time, p50/p95/p99 forecast latency, peak aggregate RSS and private artifact size. Measure upstream generation if required, manifest validation, fitting, prediction, draw/scoring work, writing and verification. An optimized path must pass the same numerical, missing-input, scoring and reproducibility checks. Benchmark a compiled or parallel path when the measured bottleneck supports it. Record any device transfer overhead for a proposed accelerator.

As a proposed development gate, the full three-mode workload proxy must finish within 30 wall minutes for each measured end-to-end run using at most four CPU workers, at most 2 GiB aggregate peak RSS of the benchmark process tree and at most 6 GiB private artifacts. Size the proxy at 11,490 targets per mode (5,726 and 5,764 simulated fold sizes), with mode-matched covariances, coefficient fits and the locked draw count. Use only synthetic or ending-year-2023-and-earlier forecast inputs to supply the target workload, cycling preflight fixtures in occurrence order with synthetic occurrence IDs if needed. Include frozen scoring and verification with synthetic outcome labels, and report throughput and worst observed numerical workload against the 2023 and stress panels. Report required upstream regeneration cost separately when using archived S04 inputs, and include any required regeneration in the 30-minute budget for a later actual replay. Confirm scale on measured workloads rather than kernel-only projections. A failed accuracy or resource gate returns to owner review before outer replay. These limits concern exploratory computation. D-05/D-06 service targets remain separately governed. [Computational engineering](../decisions.md#eng-04--profile-driven-computational-engineering)

## 7. Owner review and progression

Review the lattice and symmetric venue policy, feature set and prior strengths, two early fit blocks and covariance rule, diagnostics, missing behavior, numerical tolerances, and compute budgets before any candidate implementation or fitting. Preserve the immutable S04 champion, its archived forecasts and 2024–2025 evidence, and `residual-paired-v1` as the frozen probability benchmark. The independent residual diagnostic retains its ablation role. The Bayesian candidate's point field uses its own post-tie expected scores, with the S04 point pair retained separately. Keep the existing D-04 point, probability, interval, calibration and paired-bootstrap evaluation on unchanged populations. A model card, measured development comparison, any candidate recommendation, fresh qualified evidence, and a separately approved evaluation freeze and holdout remain subsequent gates. [D-04](VALIDATION_SPEC.md) · [Governance](../decisions.md#d-03-through-d-06--open-design-and-release-decisions)
