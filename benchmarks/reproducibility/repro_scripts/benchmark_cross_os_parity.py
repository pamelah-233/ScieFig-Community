"""Exact cross-OS hardware parity verification:
macOS Apple Silicon (MPS & CPU, exported from real ScieFig v1.3.0 macOS desktop app in 1.zip)
vs Windows 11 (NVIDIA RTX 4060 CUDA & AMD Ryzen 9 7940HS CPU)
using 100% IDENTICAL images, models, and parameters recorded in the macOS Provenance sheets.
"""
from __future__ import annotations
import os

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import DATASETS_DIR, init_sciefig_readonly

init_sciefig_readonly()

import numpy as np
import tifffile

from core.image_analysis.cellpose_backend import cellpose_device_scope, run_cellpose_labels
from core.image_analysis.he_fiber_area import (
    HE_FIBER_METHOD_BOUNDARY,
    analyze_he_fiber_area,
)
HE_FIBER_METHOD_CYTO3 = "cellpose_cyto3"

MAC_REF = {
    "he_boundary_v1": {"image": "siCON_Dex 3_1 H.tif", "device": "mps", "count": 403, "mean_px": 10524.52, "median_px": 10843.0},
    "he_cyto3":       {"image": "siCON_Dex 3_1 H.tif", "device": "mps", "count": 449, "mean_px": 10318.62, "median_px": 10666.0},
    "lam_v1":         {"image": "Subject8_BL_L_Set3_Lam.tif", "device": "mps", "count": 82, "mean_px": 5088.11, "median_px": 4229.0, "total_px": 417225},
    "lam_cyto3_mps":  {"image": "Subject8_BL_L_Set3_Lam.tif", "device": "mps", "count": 74, "mean_px": 6688.14, "median_px": 6104.5, "total_px": 494922},
    "lam_cyto3_cpu":  {"image": "Subject8_BL_L_Set3_Lam.tif", "device": "cpu", "count": 77, "mean_px": 6436.83, "median_px": 5775.0, "total_px": 495636},
}


def summarize_labels(lbl: np.ndarray) -> dict:
    cnts = np.bincount(lbl.ravel())[1:]
    cnts = cnts[cnts > 0]
    return {
        "count": int(len(cnts)),
        "total_px": int(cnts.sum()) if len(cnts) else 0,
        "mean_px": round(float(cnts.mean()), 2) if len(cnts) else 0.0,
        "median_px": round(float(np.median(cnts)), 2) if len(cnts) else 0.0,
    }


def main() -> None:
    he_path = DATASETS_DIR / "v2_he_muscle_sbiad1435" / "siCON_Dex_H_E" / "siCON_Dex 3_1 H.tif"
    lam_path = DATASETS_DIR / "v2_laminin_23wu" / "DreyerLabUO-23Wu-CrossSection-cb4b57a" / "sample_data" / "02_cleaned_images" / "sub8_BL_L_clean" / "Subject8_BL_L_Set3_Lam.tif"
    rgb_he = tifffile.imread(str(he_path))[:, :, :3]
    img_lam = tifffile.imread(str(lam_path))
    if img_lam.ndim == 3:
        img_lam = img_lam[..., 0]

    results = {"mac_reference": MAC_REF, "windows_runs": {}, "mac_vs_win_cuda_parity": {}}

    for dev in ("cuda", "cpu"):
        results["windows_runs"][dev] = {}
        with cellpose_device_scope(dev):
            for tag, meth in [("he_boundary_v1", HE_FIBER_METHOD_BOUNDARY), ("he_cyto3", HE_FIBER_METHOD_CYTO3)]:
                t0 = time.perf_counter()
                res = analyze_he_fiber_area(
                    rgb_he, {},
                    segmentation_method=meth,
                    cellpose_diameter_px=90.0,
                    min_area_px=10,
                    max_area_px=0,
                    filter_non_muscle=True,
                )
                dt = time.perf_counter() - t0
                st = summarize_labels(np.asarray(res["he_fiber_labels"], dtype=np.int32))
                st["elapsed_s"] = round(dt, 2)
                results["windows_runs"][dev][tag] = st
                print(f"[Win {dev:4s}] {tag:15s}: N={st['count']} Mean={st['mean_px']:.1f}px Med={st['median_px']:.1f}px [{dt:.1f}s]", flush=True)

            for tag, mdl in [("lam_v1", "cyto3_laminin_final_v1"), ("lam_cyto3", "cyto3")]:
                t0 = time.perf_counter()
                lbl, _ = run_cellpose_labels(img_lam, model=mdl, diameter=40.0, min_size=5, flow_threshold=0.4, cellprob_threshold=0.0, niter=200)
                dt = time.perf_counter() - t0
                st = summarize_labels(np.asarray(lbl, dtype=np.int32))
                st["elapsed_s"] = round(dt, 2)
                results["windows_runs"][dev][tag] = st
                print(f"[Win {dev:4s}] {tag:15s}: N={st['count']} Mean={st['mean_px']:.1f}px Med={st['median_px']:.1f}px [{dt:.1f}s]", flush=True)

    # Compare macOS MPS vs Windows CUDA
    for mac_k, win_k in [("he_boundary_v1", "he_boundary_v1"), ("he_cyto3", "he_cyto3"), ("lam_v1", "lam_v1"), ("lam_cyto3_mps", "lam_cyto3")]:
        m = MAC_REF[mac_k]
        w = results["windows_runs"]["cuda"][win_k]
        dn_pct = round(100.0 * (m["count"] - w["count"]) / max(w["count"], 1), 2)
        dmean_pct = round(100.0 * (m["mean_px"] - w["mean_px"]) / max(w["mean_px"], 1e-6), 2)
        dmed_pct = round(100.0 * (m["median_px"] - w["median_px"]) / max(w["median_px"], 1e-6), 2)
        results["mac_vs_win_cuda_parity"][mac_k] = {
            "mac_count": m["count"], "win_cuda_count": w["count"], "delta_count": m["count"] - w["count"], "delta_count_pct": dn_pct,
            "mac_mean_px": m["mean_px"], "win_cuda_mean_px": w["mean_px"], "delta_mean_pct": dmean_pct,
            "mac_median_px": m["median_px"], "win_cuda_median_px": w["median_px"], "delta_median_pct": dmed_pct,
        }
        print(f"[Mac MPS vs Win CUDA] {mac_k:15s}: N {m['count']} vs {w['count']} ({dn_pct:+.2f}%) | Mean {m['mean_px']:.1f} vs {w['mean_px']:.1f} ({dmean_pct:+.2f}%) | Med {m['median_px']:.1f} vs {w['median_px']:.1f} ({dmed_pct:+.2f}%)", flush=True)

    out_p = Path(os.environ.get("SCIEFIG_REPRO_DIR", ".")) / "mac_vs_win_parity.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"[SAVED] {out_p}", flush=True)


if __name__ == "__main__":
    main()
