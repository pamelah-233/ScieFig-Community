# ScieFig v1.3.0 reproducibility scripts

## Checks using the supplied files

Keep release_repro_pack and repro_scripts together. From repro_scripts run the following commands.

    python verify_repro_pack.py
    python verify_he01.py

The first check uses the Python standard library. It compares the manifest, metric rows and source paths, and checks selected study totals. The second uses NumPy and SciPy. It performs one-to-one Hungarian matching within 15 pixels on the supplied HE_M2806 coordinates, excludes objects marked excluded and checks all cells of the matched confusion matrix. Its two F1 values refer to automatically classified matched objects and to all central nuclei, respectively.

## Additional inputs for rerunning analyses

The archive contains derived data. Raw images, individual questionnaires, the audit key and intermediate segmentation masks are not bundled. The full plotting scripts require the original study directory hierarchy including intermediate results. They cannot recreate every figure from these summaries alone.

- SCIEFIG_ROOT points to a ScieFig source checkout containing core/. Install its dependencies and see requirements_repro.txt. Run the Cellpose-SAM comparator in a separate environment.
- SCIEFIG_STUDY_DIR points to the study workspace containing datasets/, results/ and version-specific analysis inputs. SCIEFIG_DATASETS_DIR can override datasets/.
- SCIEFIG_REPRO_DIR is a writable output directory. Use an empty directory to avoid reusing cached masks during benchmarking. Place the HuashanMuscle ROI TIFFs and dystrophy_analysis_summary.csv under datasets/v5_human_he/huashan_roi/. Run both fiber scripts before nuclei_and_stats, then run singlethread_cpu_timing on the generated working JSON. This replaces the nuclear timing fields in the working file.
- The Groovy script takes the output directory followed by the ROI TIFF directory as arguments in QuPath 0.7.1.
- The reader scoring script requires the original XLSX files and timing_images/ under SCIEFIG_HUMAN_STUDY_DIR and a JSON key at SCIEFIG_AUDIT_KEY. Summary results are included separately.
