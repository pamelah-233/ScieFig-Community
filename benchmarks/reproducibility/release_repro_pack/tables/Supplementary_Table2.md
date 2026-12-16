# Supplementary Table 2 | Complete `S-BIAD1497` in vivo regeneration scale-transfer statistics and cross-algorithm models (`n = 18` mouse sections)

## Part A | Same-Model Transfer Shift (`Cellpose-SAM + ScieFig EDT/QC` minus `Cellpose-SAM (default)`)

| Scope / Contrast | n | Mean ΔCSA (μm²) | Median ΔCSA (μm²) | 95% Confidence Interval (μm²) | Positive Pairs | Statistical Test & *P*-value |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Overall 18-image paired shift** | 18 | **+703.3** | **+298.3** | *t*-CI `[+202.9, +1,203.8]`<br>Bootstrap CI `[+304.2, +1,200.7]` | **15 / 18** | **Two-sided paired Wilcoxon *W* = 6.0, *P* = 1.07 × 10⁻⁴**<br>**Paired *t*(17) = 2.965, *P* = 0.0087** |
| Day 7 paired shift | 6 | +181.4 | — | — | — | Within-day stratum |
| Day 14 paired shift | 6 | +629.4 | — | — | — | Within-day stratum |
| Day 28 paired shift | 6 | +1,299.2 | — | — | — | Within-day stratum |
| **Across-day equality of shifts** | 18 (6/day) | — | — | — | — | **Welch ANOVA *F*(2, 7.52) = 2.62, *P* = 0.1373**<br>Brown–Forsythe variance test *P* = 0.0372<br>Ordinary ANOVA *P* = 0.1543; Blocked *P* = 0.1013 |
| Day 14 − Day 7 contrast | 6 vs 6 | +448.0 | — | Welch 95% CI `[−215, +1,111]` | — | Unadjusted Welch *P* = 0.152 |
| Day 28 − Day 7 contrast | 6 vs 6 | +1,117.8 | — | Welch 95% CI `[−449, +2,685]` | — | Unadjusted Welch *P* = 0.128 |
| Day 28 − Day 14 contrast | 6 vs 6 | +669.8 | — | Welch 95% CI `[−952, +2,292]` | — | Unadjusted Welch *P* = 0.355 |

## Part B | Per-Algorithm Day 7 → Day 28 Trajectories & Paired Offset Relative to ScieFig (Zero-Detection Coded as `NA`)

| Algorithm Configuration | Valid n | Day 7 Mean ± SD (μm²) | Day 14 Mean ± SD (μm²) | Day 28 Mean ± SD (μm²) | Day 7→28 Change | One-Way Day ANOVA *P* | Paired Offset vs ScieFig [95% CI] (μm²) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`ScieFig` (LamV1 + Blind EDT + High-BG QC)** | 18 | 1,709.5 ± 543.9 | 2,446.6 ± 673.4 | 3,124.2 ± 643.3 | **+82.8%** | **0.0049** | Reference (0) |
| **`Cellpose-SAM + ScieFig EDT/QC`** | 18 | 1,597.0 ± 377.7 | 2,476.4 ± 703.1 | 2,777.2 ± 702.3 | **+73.9%** | **0.0122** | **−143** [−364, +78] (**−83% offset**) |
| `Stock cyto3 + ScieFig EDT/QC` | 18 | 1,473.2 ± 513.7 | 2,225.5 ± 686.0 | 2,764.0 ± 411.3 | **+87.6%** | **0.0036** | −272 [−398, −146] |
| `Cellpose-SAM (default)` | 18 | 1,415.6 ± 443.6 | 1,846.9 ± 445.6 | 1,478.0 ± 938.7 | +4.4% | 0.4822 | −847 [−1,399, −295] |
| `MuscleJ2` | 18 | 948.3 ± 241.3 | 1,314.8 ± 570.9 | 2,147.5 ± 864.2 | +126.5% | 0.0121 | −957 [−1,187, −726] |
| `Myotally V1` (1 NA at `5D_BALBc D7`) | 17 | 758.7 ± 386.4 | 1,211.4 ± 725.9 | 1,921.6 ± 277.4 | +153.3% | 0.0065 | −1,108 [−1,359, −857] |

## Part C | Secondary Four-Algorithm Interaction Models (`ML LMM` & `RM-ANOVA`, Zero-Fill-Free)

| Model Suite | Valid Obs (Mice) | Algorithm Main Effect (LMM) | `Algorithm × Time` LRT (LMM) | Complete-Case RM-ANOVA `Algorithm × Time` |
| :--- | :---: | :---: | :---: | :---: |
| **Native Workflows** (`ScieFig`, `CP-SAM (def)`, `MuscleJ2`, `Myotally V1`) | 71 (17 complete) | *P* = 7.21 × 10⁻⁷ | **$\chi^2(6) = 15.47, P = 0.0169$** | $F = 2.34, P_{\text{unc}} = 0.0486, P_{\text{GG}} = 0.0964$ ($\varepsilon = 0.540$) |
| **After ScieFig EDT/QC Transfer** (`ScieFig`, `CP-SAM+SF EDT`, `Stock+SF EDT`, `MuscleJ2`) | 72 (18 complete) | *P* = 4.28 × 10⁻¹² | $\chi^2(6) = 7.22, P = 0.3012$ (NS) | $F = 1.07, P_{\text{unc}} = 0.3931, P_{\text{GG}} = 0.3894$ ($\varepsilon = 0.741$) |
