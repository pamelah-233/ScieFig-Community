"""True single-slide sequential CPU wall-clock timing for ScieFig 0 MB he_refined nuclear engine
across all 67 standardized HuashanMuscle clinical human H&E biopsies (2,734 x 2,734 px = 7.5 MP).
Verifies 100.0% deterministic count parity against existing huashan67_full_cohort_summary.json,
records both single-slide sequential time (nuc_elapsed_s) and prior 6-thread batch time
(nuc_elapsed_6thread_s), and updates huashan67_full_cohort_summary.json in place.
"""
from __future__ import annotations
import os

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import DATASETS_DIR, init_sciefig_readonly

init_sciefig_readonly()

import tifffile
from core.image_analysis.nuclei_counting import count_nuclei

DS_H = DATASETS_DIR / "v5_human_he" / "huashan_roi"
H67_JSON = Path(os.environ.get("SCIEFIG_REPRO_DIR", ".")) / "huashan67_full_cohort_summary.json"


def main() -> None:
    d = json.loads(H67_JSON.read_text(encoding="utf-8"))
    recs = d["per_biopsy"]
    print(f"[Single-Thread Sequential 67-Biopsy CPU Nuclear Timing] Running {len(recs)} slides...", flush=True)

    # Warmup 1 tiny crop so JIT/OpenCV/scikit-image import overhead is excluded
    first_rgb = tifffile.imread(str(DS_H / f"{recs[0]['sample_id']}_ROI.tiff"))[:, :, :3]
    _ = count_nuclei(first_rgb[:256, :256], stain="he", method="he_refined", diameter_px=14.0, min_area_px=10, max_area_px=800)

    seq_times: list[float] = []
    par_times: list[float] = []
    mismatches = 0
    for idx, rec in enumerate(recs, 1):
        sid = rec["sample_id"]
        rgb = tifffile.imread(str(DS_H / f"{sid}_ROI.tiff"))[:, :, :3]
        t0 = time.perf_counter()
        nres = count_nuclei(rgb, stain="he", method="he_refined", diameter_px=14.0, min_area_px=10, max_area_px=800)
        dt_s = time.perf_counter() - t0
        n_nuc = int(len(nres["nuclei"]))
        if n_nuc != int(rec["total_nuclei_he_refined"]):
            mismatches += 1
            print(f"  [WARN] {sid}: count {n_nuc} != prev {rec['total_nuclei_he_refined']}", flush=True)
        old_par = rec.get("nuc_elapsed_6thread_s", rec["nuc_elapsed_s"])
        rec["nuc_elapsed_6thread_s"] = round(float(old_par), 2)
        rec["nuc_elapsed_s"] = round(dt_s, 2)
        seq_times.append(dt_s)
        par_times.append(float(old_par))
        if idx % 10 == 0 or idx == len(recs):
            print(f"  [{idx:02d}/{len(recs)}] {sid}: {dt_s:.2f}s (n={n_nuc}; running med={statistics.median(seq_times):.2f}s)", flush=True)

    med_seq = round(float(statistics.median(seq_times)), 2)
    mean_seq = round(float(statistics.mean(seq_times)), 2)
    med_par = round(float(statistics.median(par_times)), 2)
    d["median_nuc_elapsed_s"] = med_seq
    d["mean_nuc_elapsed_s"] = mean_seq
    d["min_nuc_elapsed_s"] = round(min(seq_times), 2)
    d["max_nuc_elapsed_s"] = round(max(seq_times), 2)
    d["median_nuc_elapsed_6thread_s"] = med_par
    d["timing_protocol"] = "single-slide sequential wall-clock on Windows 11 Ryzen 9 7940HS CPU (0 MB he_refined); nuc_elapsed_6thread_s preserves 6-thread batch throughput"
    if mismatches: raise ValueError("Count mismatch, results not overwritten")
    H67_JSON.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[DONE] 67-biopsy single-thread CPU nuclear timing:")
    print(f"  Deterministic count mismatches: {mismatches}/67")
    print(f"  Sequential median: {med_seq:.2f} s | mean: {mean_seq:.2f} s | range: {min(seq_times):.2f}-{max(seq_times):.2f} s")
    print(f"  Prior 6-thread median: {med_par:.2f} s (effective throughput {med_par/6:.2f} s/slide)")


if __name__ == "__main__":
    main()
