# ScieFig v1.3.0 — Manuscript Reproducibility & Source Data Package

This directory contains the synchronized benchmark source data, summary tables, parameter-level weight audit, twelve-reader human validation data (anonymized `R1`–`R14`), `HE_M2806` full-slide manual and native `QuPath v0.7.1` nuclear audit logs, and Windows/macOS cross-platform parity records supporting:

> **Systematic quantification biases in skeletal muscle microscopy mitigated by task-routed analysis in ScieFig**

## Contents

- `master_benchmark_results.csv` / `master_benchmark_results.json`: Master table of all locked quantitative metrics reported in the manuscript, Table 1, Supplementary Table 1, and Supplementary Table 2 (`100%` row-count and SHA-256 synchronized).
- `source_data/`: Per-cohort machine-readable JSON/CSV source data underlying Figures 1–9 and Supplementary Figures 1–7:
  - `pubmed_muscle_trends.json`: PubMed (2005–2025) and PMC (2021–2025) bibliometrics (Fig. 1a–b).
  - `p0_revision_summary.json`, `cpu_audit_metrics.json`, `sciefig_p0_p1_complete.json`: `23Wu` 2×2×2 factorial ablation, 11-configuration intervals, matched-scale `Vanilla cyto3 (d=140)` comparison, blind-EDT 6-scale window, degradation stress tests, `S-BIAD1435` mouse H&E, `S-BIAD1497` 18-mouse regeneration, and multiplex CNF% Rules A–D (Figs. 2–4, 6–7; Supp. Figs. 3, 4, 6).
  - `bm1_fluorescence_nuclei.json`, `gpu_competitors_summary.json`, `gpu_gaps_summary.json`: `BBBC039v1`, `S-BIAD634`, `MyoFuse`, `TRUEFAD`, primary MuSCs, and `C2C12` benchmarks (Figs. 3, 5; Supp. Fig. 1).
  - `huashan67_full_cohort_summary.json`, `huashan67_myopath_official_fat_filter.json`: Full-cohort 67 clinical human biopsies (`HuashanMuscle`, 43,232 valid myofibers, 175,031 audited nuclei), including `MyoPath Groovy`, `MyoPath +OwnFat` (official `Fat in muscle.json`, `Eosin OD < 0.1`), `ScieFig Adapted c3 (No Filter)`, and `ScieFig v1.3.0` (Figs. 4e–h, 8a–e,i; Supp. Fig. 3b,f).
  - `he01_human_vs_sciefig_summary.json`, `real_qupath_myopath_summary.json`: Full-slide clinical `HE_M2806` (`HE-01`) three-class manual nuclear point validation (`1,844` clicks in 29.0 min) versus `ScieFig v1.3.0` (0 MB CPU `he_refined`) and native Java `QuPath v0.7.1` `MyoPath` (`th = 0.40` & `th = 0.10`, $r_p \ge 0.7$ & $r_p > 0.3$; Fig. 8g–h; Supp. Fig. 7a–f).
  - `tnbc_vanilla_cyto3.json`, `tnbc_cpsam.json`: `TNBC` pixel-level human H&E nuclear GT (`n = 50` slides, 4,056 GT) same-generation deep-learning baselines (Fig. 8f).
  - `human_study_12readers_summary.json`: Twelve-reader independent non-author blinded segmentation audit (216 reviews, `ICC(2,1) = 0.832`), 24 paired timing runs (15.3× GPU / 6.9× CPU, reader-level *P* = 0.00049), and nine-reader hand-traced polygon inter-observer variability analysis (36 pairs/image; Fig. 9a–f; Supp. Fig. 5a–c).
  - `mac_vs_win_parity.json`: Native cross-OS verification between macOS Apple Silicon (`MPS` / `ARM64 CPU`) and Windows 11 (`RTX 4060 CUDA` / `Ryzen 9 CPU`) (Fig. 9i; Supp. Table 1B).
  - `weight_parameter_audit.json`: Complete parameter-by-parameter L2 shift audit across all 6,600,843 `cyto3` weights plus SHA-256 hashes (Methods; Supp. Table 1).
  - `myov_avian_he.json`, `units_pseudoreplication.csv`, `regen_paired_shifts.json`, `subtyping_23wu.json`, `sbiad1435_he_15slides.json`: Supporting reference and statistical tables.
- `tables/`: Markdown source of Table 1, Supplementary Table 1, and Supplementary Table 2.
- `repro_scripts/`: Sanitized, portable benchmark and figure-reproduction scripts with `requirements_repro.txt` and usage instructions.
- `SHA256SUMS.txt`: Cryptographic SHA-256 integrity manifest covering every file in this package.

## Public Raw Datasets (Not Redistributed Here)

Raw microscopy images are obtained directly from their original open repositories under their respective licenses:
- `23Wu` Human Laminin Biopsies (MIT): https://doi.org/10.5281/zenodo.20532642
- `BBBC039v1` Nuclei (CC0): https://bbbc.broadinstitute.org/BBBC039
- `S-BIAD634` Multi-Tissue Nuclei (CC-BY 4.0): https://www.ebi.ac.uk/biostudies/bioimages/studies/S-BIAD634
- `MyoFuse` Fusion Benchmark (CC-BY 4.0): https://doi.org/10.5281/zenodo.14731491
- `S-BIAD1435` Mouse TA H&E (CC0): https://www.ebi.ac.uk/biostudies/bioimages/studies/S-BIAD1435
- `HuashanMuscle` Clinical Human H&E Biopsies (CC BY-NC 4.0): https://myotoolkit.huashanmuscle.com
- `TNBC` Human H&E Nuclear GT (CC-BY 4.0): https://doi.org/10.5281/zenodo.1175282
- `MyoV` Avian H&E Reference: https://github.com/Gu-S-Lab/MyoV
- `C2C12` Brightfield + Hoechst (CC-BY 4.0): https://doi.org/10.5281/zenodo.11191023
- `TRUEFAD` Crossing Myotubes (MIT): https://github.com/truefad
- `S-BIAD1497` 18-Mouse Regeneration (CC0): https://www.ebi.ac.uk/biostudies/bioimages/studies/S-BIAD1497
- `MyoSight` Native Zeiss `.czi` WT / *mdx* Soleus: https://github.com/LyleBabcock/MyoSight

## Additional numerical inputs

- musc_per_fov.csv contains the 23 field-level summaries for Fig. 5 and Supplementary Fig. 5. Field IDs follow the same row order as the source workbook.
- truefad_6fields.json contains per-image tube counts and rim measurements for Fig. 5.
- he01_manual_points.csv and he01_sciefig_points.csv contain HE_M2806 point classes and x/y coordinates in pixels. The original manual export retained the in-progress flag because the end button was not pressed. The study team confirmed that the entire image had been examined. The recorded interval was 1,739.24 seconds.
