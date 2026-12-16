"""Run ScieFig v1.3.0 (H&E Boundary v1 + deterministic void guard + conditional 1.5x rescue)
AND unfiltered ScieFig Adapted c3 (No Filter) across ALL available standardized 2.25 mm^2 HuashanMuscle biopsies (up to n=67).
Reuses existing cached .npz overlays for the initial 15 biopsies; saves resumable checkpoints.
"""
from __future__ import annotations
import os

import csv
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import DATASETS_DIR, init_sciefig_readonly

init_sciefig_readonly()

import numpy as np
import tifffile
from skimage.measure import regionprops

from core.image_analysis.cellpose_backend import cellpose_device_scope
from core.image_analysis.he_fiber_area import (
    HE_FIBER_METHOD_BOUNDARY,
    _is_he_void,
    analyze_he_fiber_area,
)

DS_H = DATASETS_DIR / "v5_human_he" / "huashan_roi"
OUT_DIR = Path(os.environ.get("SCIEFIG_REPRO_DIR", "."))
OV_DIR = OUT_DIR / "overlays"
OV_DIR.mkdir(parents=True, exist_ok=True)


def strip_border(labels: np.ndarray) -> np.ndarray:
    b = (
        set(np.unique(labels[0, :]))
        | set(np.unique(labels[-1, :]))
        | set(np.unique(labels[:, 0]))
        | set(np.unique(labels[:, -1]))
    )
    b.discard(0)
    if not b:
        return labels
    out = labels.copy()
    out[np.isin(out, list(b))] = 0
    return out


def compute_metrics(full_labels: np.ndarray, um_per_px: float, rgb: np.ndarray) -> dict:
    interior = strip_border(full_labels)
    cnts_all = np.bincount(interior.ravel())[1:]
    cnts_all = cnts_all[cnts_all > 0]
    areas_um2_all = cnts_all.astype(np.float64) * (um_per_px ** 2)
    n_all = int(len(areas_um2_all))
    sub250_pct = float(np.mean(areas_um2_all < 250.0) * 100.0) if n_all else 100.0

    valid_mask = (areas_um2_all >= 100.0) & (areas_um2_all <= 30000.0)
    areas = areas_um2_all[valid_mask]
    n_valid = int(len(areas))

    r_ch = rgb[..., 0].astype(np.float32)
    g_ch = rgb[..., 1].astype(np.float32)
    b_ch = rgb[..., 2].astype(np.float32)
    lum = (r_ch + g_ch + b_ch) / 3.0
    rg = r_ch - g_ch
    ids = np.unique(interior); ids = ids[ids > 0]
    cnts = np.bincount(interior.ravel())
    s_lum = np.bincount(interior.ravel(), weights=lum.ravel())
    s_rg = np.bincount(interior.ravel(), weights=rg.ravel())
    s_g = np.bincount(interior.ravel(), weights=g_ch.ravel())
    rem_pale = 0
    for i in ids:
        a = cnts[i] * (um_per_px ** 2)
        if 100.0 <= a <= 30000.0:
            if (s_lum[i] / cnts[i] > 210.0 and s_rg[i] / cnts[i] < 35.0) or (s_g[i] / cnts[i] > 205.0):
                rem_pale += 1

    if n_valid == 0:
        return {
            "count_raw_interior": n_all, "count_valid": 0, "sub250_pct": round(sub250_pct, 2),
            "atrophic_lt500_pct": 0.0, "mean_csa_um2": 0.0, "median_csa_um2": 0.0,
            "std_csa_um2": 0.0, "fiber_cv": 0.0, "iqr_csa_um2": 0.0,
            "remaining_pale_objects": rem_pale, "remaining_pale_pct": 0.0,
        }
    mean_a = float(np.mean(areas))
    med_a = float(np.median(areas))
    std_a = float(np.std(areas, ddof=1)) if n_valid > 1 else 0.0
    cv = std_a / mean_a if mean_a > 0 else 0.0
    q25, q75 = np.percentile(areas, [25, 75])
    return {
        "count_raw_interior": n_all,
        "count_valid": n_valid,
        "sub250_pct": round(sub250_pct, 2),
        "atrophic_lt500_pct": round(float(np.mean(areas < 500.0) * 100.0), 2),
        "mean_csa_um2": round(mean_a, 1),
        "median_csa_um2": round(med_a, 1),
        "std_csa_um2": round(std_a, 1),
        "fiber_cv": round(cv, 4),
        "iqr_csa_um2": round(float(q75 - q25), 1),
        "remaining_pale_objects": int(rem_pale),
        "remaining_pale_pct": round(rem_pale / max(n_valid, 1) * 100.0, 2),
    }


def main() -> None:
    rows_csv = {}
    with (DS_H / "dystrophy_analysis_summary.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if float(r["roi_area_um2"]) > 2e6:
                rows_csv[r["sample_id"]] = r

    avail = sorted(sid for sid in rows_csv if (DS_H / f"{sid}_ROI.tiff").exists())
    print(f"[Huashan67 ScieFig] Found {len(avail)}/{len(rows_csv)} standardized 2.25 mm^2 biopsies on disk.", flush=True)

    ckpt_p = OUT_DIR / "huashan67_sciefig_results.json"
    done_map = {}
    if ckpt_p.exists():
        for rec in json.loads(ckpt_p.read_text(encoding="utf-8")).get("per_biopsy", []):
            done_map[rec["sample_id"]] = rec

    with cellpose_device_scope("cuda"):
        for idx, sid in enumerate(avail, 1):
            ov_v130 = OV_DIR / f"{sid}_sciefig_he_v1_v130.npz"
            ov_raw = OV_DIR / f"{sid}_sciefig_he_v1.npz"
            if sid in done_map and ov_v130.exists() and ov_raw.exists():
                continue

            rgb = tifffile.imread(str(DS_H / f"{sid}_ROI.tiff"))[:, :, :3]
            um_per_px = math.sqrt(float(rows_csv[sid]["roi_area_um2"]) / (rgb.shape[0] * rgb.shape[1]))

            t0 = time.perf_counter()
            if ov_raw.exists():
                lbl_raw = np.load(ov_raw)["labels"].astype(np.int32)
            else:
                res_raw = analyze_he_fiber_area(
                    rgb, {},
                    segmentation_method=HE_FIBER_METHOD_BOUNDARY,
                    cellpose_diameter_px=90.0,
                    min_area_px=80,
                    max_area_px=0,
                    filter_non_muscle=False,
                )
                lbl_raw = np.asarray(res_raw["he_fiber_labels"], dtype=np.int32)
                np.savez_compressed(ov_raw, labels=lbl_raw.astype(np.uint16), um_per_px=np.float64(um_per_px))

            excluded_voids = 0
            recovered_fibers = 0
            if ov_v130.exists():
                z130 = np.load(ov_v130)
                lbl_v130 = z130["labels"].astype(np.int32)
                excluded_voids = int(z130["excluded_void_count"]) if "excluded_void_count" in z130 else int(z130.get("excluded_voids", 0))
                recovered_fibers = int(z130["recovered_fiber_count"]) if "recovered_fiber_count" in z130 else int(z130.get("recovered_fibers", 0))
            else:
                # Check void trigger on raw pass; run full end-to-end analyze_he_fiber_area(filter_non_muscle=True)
                # whenever void-rich recovery gate triggers (excl >= 5 and excl/total >= 0.10)
                n_raw_ids = int(lbl_raw.max())
                keep = np.ones(n_raw_ids + 1, dtype=bool)
                keep[0] = False
                rps = regionprops(lbl_raw)
                tot_cand = len(rps)
                for rp in rps:
                    if _is_he_void(rgb, rp):
                        keep[rp.label] = False
                        excluded_voids += 1
                will_recover = (excluded_voids >= 5) and (excluded_voids / max(tot_cand, 1) >= 0.10)
                if will_recover:
                    res_v130 = analyze_he_fiber_area(
                        rgb, {},
                        segmentation_method=HE_FIBER_METHOD_BOUNDARY,
                        cellpose_diameter_px=90.0,
                        min_area_px=80,
                        max_area_px=0,
                        filter_non_muscle=True,
                    )
                    lbl_v130 = np.asarray(res_v130["he_fiber_labels"], dtype=np.int32)
                    vf = res_v130["analysis_metadata"]["he_void_filter"]
                    excluded_voids = int(vf["excluded_count"])
                    recovered_fibers = int(vf["recovered_count"])
                else:
                    lbl_v130 = np.where(keep[lbl_raw], lbl_raw, 0).astype(np.int32)
                    recovered_fibers = 0
                np.savez_compressed(ov_v130, labels=lbl_v130.astype(np.uint16), um_per_px=np.float64(um_per_px),
                                    excluded_void_count=np.int32(excluded_voids), recovered_fiber_count=np.int32(recovered_fibers))
            dt = time.perf_counter() - t0

            m_raw = compute_metrics(lbl_raw, um_per_px, rgb)
            m_v130 = compute_metrics(lbl_v130, um_per_px, rgb)
            rec = {
                "sample_id": sid,
                "um_per_px": round(um_per_px, 6),
                "elapsed_s": round(dt, 2),
                "excluded_voids": excluded_voids,
                "recovered_fibers": recovered_fibers,
                "sciefig_nofilter": m_raw,
                "sciefig_v130": m_v130,
            }
            done_map[sid] = rec
            if idx % 5 == 0 or idx == len(avail):
                out_list = [done_map[s] for s in avail if s in done_map]
                ckpt_p.write_text(json.dumps({"n_biopsies": len(out_list), "per_biopsy": out_list}, indent=2), encoding="utf-8")
            print(f"  [{idx:02d}/{len(avail)}] {sid}: v130 N={m_v130['count_valid']} Med={m_v130['median_csa_um2']} CV={m_v130['fiber_cv']:.3f} Sh={m_v130['sub250_pct']:.2f}% (rawPale={m_raw['remaining_pale_objects']}->v130Pale={m_v130['remaining_pale_objects']}) [{dt:.1f}s]", flush=True)

    out_list = [done_map[s] for s in avail if s in done_map]
    ckpt_p.write_text(json.dumps({"n_biopsies": len(out_list), "per_biopsy": out_list}, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {len(out_list)} biopsies to {ckpt_p}", flush=True)


if __name__ == "__main__":
    main()
