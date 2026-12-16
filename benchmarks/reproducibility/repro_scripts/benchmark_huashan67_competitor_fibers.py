"""Run Cellpose-SAM (default, 1.23 GB) AND MyoPath '26 Groovy segmentation layer (cpsam, d=100um, flow=3.0)
across ALL available standardized 2.25 mm^2 HuashanMuscle biopsies (up to n=67).
Reuses existing .npz overlays for the initial 15 biopsies; loads cpsam ONCE on CUDA.
Runs inside work/sr_paper/baselines/new_competitors/venv.
"""
from __future__ import annotations

import csv
import json
import math
import os
import time
from pathlib import Path

os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import numpy as np
import tifffile
from cellpose import models as cp_models

from _bootstrap import DATASETS_DIR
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


def compute_metrics(full_labels: np.ndarray, um_per_px: float) -> dict:
    interior = strip_border(full_labels)
    cnts_all = np.bincount(interior.ravel())[1:]
    cnts_all = cnts_all[cnts_all > 0]
    areas_um2_all = cnts_all.astype(np.float64) * (um_per_px ** 2)
    n_all = int(len(areas_um2_all))
    sub250_pct = float(np.mean(areas_um2_all < 250.0) * 100.0) if n_all else 100.0

    valid_mask = (areas_um2_all >= 100.0) & (areas_um2_all <= 30000.0)
    areas = areas_um2_all[valid_mask]
    n_valid = int(len(areas))
    if n_valid == 0:
        return {
            "count_raw_interior": n_all, "count_valid": 0, "sub250_pct": round(sub250_pct, 2),
            "mean_csa_um2": 0.0, "median_csa_um2": 0.0, "fiber_cv": 0.0,
        }
    mean_a = float(np.mean(areas))
    med_a = float(np.median(areas))
    std_a = float(np.std(areas, ddof=1)) if n_valid > 1 else 0.0
    cv = std_a / mean_a if mean_a > 0 else 0.0
    return {
        "count_raw_interior": n_all,
        "count_valid": n_valid,
        "sub250_pct": round(sub250_pct, 2),
        "mean_csa_um2": round(mean_a, 1),
        "median_csa_um2": round(med_a, 1),
        "fiber_cv": round(cv, 4),
    }


def main() -> None:
    rows_csv = {}
    with (DS_H / "dystrophy_analysis_summary.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if float(r["roi_area_um2"]) > 2e6:
                rows_csv[r["sample_id"]] = r

    avail = sorted(sid for sid in rows_csv if (DS_H / f"{sid}_ROI.tiff").exists())
    print(f"[Huashan67 CP-SAM + MyoPath Groovy] Found {len(avail)}/{len(rows_csv)} biopsies on disk.", flush=True)

    ckpt_p = OUT_DIR / "huashan67_cpsam_myopath_results.json"
    done_map = {}
    if ckpt_p.exists():
        for rec in json.loads(ckpt_p.read_text(encoding="utf-8")).get("per_biopsy", []):
            done_map[rec["sample_id"]] = rec

    model = None
    for idx, sid in enumerate(avail, 1):
        ov_cp = OV_DIR / f"{sid}_cpsam_default.npz"
        ov_mp = OV_DIR / f"{sid}_myopath_cpsam.npz"
        if sid in done_map and ov_cp.exists() and ov_mp.exists():
            continue

        rgb = tifffile.imread(str(DS_H / f"{sid}_ROI.tiff"))[:, :, :3]
        um_per_px = math.sqrt(float(rows_csv[sid]["roi_area_um2"]) / (rgb.shape[0] * rgb.shape[1]))

        t0 = time.perf_counter()
        if ov_cp.exists():
            lbl_cp = np.load(ov_cp)["labels"].astype(np.int32)
        else:
            if model is None:
                model = cp_models.CellposeModel(gpu=True)
            masks_cp, _, _ = model.eval(rgb, diameter=None)
            lbl_cp = masks_cp.astype(np.int32)
            np.savez_compressed(ov_cp, labels=lbl_cp, um_per_px=um_per_px)

        if ov_mp.exists():
            lbl_mp = np.load(ov_mp)["labels"].astype(np.int32)
        else:
            if model is None:
                model = cp_models.CellposeModel(gpu=True)
            d_px = 100.0 / um_per_px
            masks_mp, _, _ = model.eval(rgb, diameter=d_px, flow_threshold=3.0, cellprob_threshold=0.0)
            lbl_mp = masks_mp.astype(np.int32)
            np.savez_compressed(ov_mp, labels=lbl_mp, um_per_px=um_per_px)
        dt = time.perf_counter() - t0

        m_cp = compute_metrics(lbl_cp, um_per_px)
        m_mp = compute_metrics(lbl_mp, um_per_px)
        done_map[sid] = {
            "sample_id": sid,
            "um_per_px": round(um_per_px, 6),
            "elapsed_s": round(dt, 2),
            "cpsam_default": m_cp,
            "myopath_groovy": m_mp,
        }
        if idx % 5 == 0 or idx == len(avail):
            out_list = [done_map[s] for s in avail if s in done_map]
            ckpt_p.write_text(json.dumps({"n_biopsies": len(out_list), "per_biopsy": out_list}, indent=2), encoding="utf-8")
        print(f"  [{idx:02d}/{len(avail)}] {sid}: CP-SAM Sh={m_cp['sub250_pct']:.1f}% N={m_cp['count_valid']} | MyoPath Sh={m_mp['sub250_pct']:.1f}% N={m_mp['count_valid']} Med={m_mp['median_csa_um2']} [{dt:.1f}s]", flush=True)

    out_list = [done_map[s] for s in avail if s in done_map]
    ckpt_p.write_text(json.dumps({"n_biopsies": len(out_list), "per_biopsy": out_list}, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {len(out_list)} biopsies to {ckpt_p}", flush=True)


if __name__ == "__main__":
    main()
