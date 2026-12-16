"""Full-cohort HuashanMuscle (all available standardized 2.25 mm^2 biopsies, up to n=67):
1) Transparently evaluates ALL fiber arms:
   - Cellpose-SAM (default, 1.23 GB)
   - MyoPath '26 (Groovy seg. layer, 1.23 GB, no fat classifier)
   - MyoPath '26 (Groovy + deterministic fat-void filter)
   - ScieFig Adapted c3 (No Filter, 26.6 MB)
   - ScieFig v1.3.0 (26.6 MB + Void Guard + 1.5x Rescue)
   - Reference: Published MyoPath Full Pipeline CSV (QuPath fat classifier + watershed + Python)
2) Runs 0 MB deterministic zero-weight CPU he_refined + Body-Edge r10/R in parallel across CPU cores
   for ALL biopsies and computes CNF% across ALL 5 arms:
   - CP-SAM (default) fibers + he_refined nuclei
   - Naive Centroid (no Body-Edge guard) on ScieFig fibers
   - MyoPath '26 Groovy fibers + he_refined nuclei
   - MyoPath '26 Groovy (+Fat Filter) fibers + he_refined nuclei
   - ScieFig v1.3.0 (26.6 MB fiber + 0 MB CPU he_refined + Body-Edge r10/R)
3) Computes full-cohort continuous concordance (Pearson r, Spearman rho, MAE, QC pass)
   AND unbiased full-cohort tertile / median pathology stratification (NO extreme-only spectrum bias!).
"""
from __future__ import annotations
import os

import csv
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import DATASETS_DIR, init_sciefig_readonly

init_sciefig_readonly()

import numpy as np
import tifffile
from scipy import ndimage as ndi
from scipy import stats
from skimage.measure import regionprops

from core.image_analysis.he_fiber_area import _is_he_void
from core.image_analysis.muscle_nuclei import classify_fiber_nuclei
from core.image_analysis.nuclei_counting import count_nuclei

DS_H = DATASETS_DIR / "v5_human_he" / "huashan_roi"
OUT_DIR = Path(os.environ.get("SCIEFIG_REPRO_DIR", "."))
OV_DIR = OUT_DIR / "overlays"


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


def apply_fat_void_filter(labels: np.ndarray, rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """Apply ScieFig's exact deterministic non-muscle white-void filter (_is_he_void) to any fiber mask."""
    keep = np.ones(int(labels.max()) + 1, dtype=bool)
    keep[0] = False
    excl = 0
    for rp in regionprops(labels):
        if _is_he_void(rgb, rp):
            keep[rp.label] = False
            excl += 1
    return np.where(keep[labels], labels, 0).astype(np.int32), excl


def compute_fiber_metrics(full_labels: np.ndarray, um_per_px: float) -> dict:
    interior = strip_border(full_labels)
    cnts_all = np.bincount(interior.ravel())[1:]
    cnts_all = cnts_all[cnts_all > 0]
    areas_all = cnts_all.astype(np.float64) * (um_per_px ** 2)
    n_all = int(len(areas_all))
    sub250_pct = float(np.mean(areas_all < 250.0) * 100.0) if n_all else 100.0
    areas = areas_all[(areas_all >= 100.0) & (areas_all <= 30000.0)]
    n_valid = int(len(areas))
    if n_valid == 0:
        return {"count_raw_interior": n_all, "count_valid": 0, "sub250_pct": round(sub250_pct, 2),
                "mean_csa_um2": 0.0, "median_csa_um2": 0.0, "fiber_cv": 0.0}
    mean_a = float(np.mean(areas)); med_a = float(np.median(areas))
    std_a = float(np.std(areas, ddof=1)) if n_valid > 1 else 0.0
    return {
        "count_raw_interior": n_all, "count_valid": n_valid, "sub250_pct": round(sub250_pct, 2),
        "mean_csa_um2": round(mean_a, 1), "median_csa_um2": round(med_a, 1),
        "fiber_cv": round(std_a / mean_a if mean_a > 0 else 0.0, 4),
    }


def naive_centroid_cnf(flbl: np.ndarray, nlbl: np.ndarray, frac: float = 0.20) -> float:
    f_ids = np.unique(flbl); f_ids = f_ids[f_ids > 0]
    if len(f_ids) == 0:
        return 0.0
    dist = np.zeros(flbl.shape, dtype=np.float32)
    radii = {}
    for p in regionprops(flbl):
        sl = p.slice
        m = flbl[sl] == p.label
        d = ndi.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
        dist[sl][m] = d[m]
        radii[p.label] = max(float(d.max()), 1.0)
    cnf_fibers = set()
    for np_r in regionprops(nlbl):
        cy, cx = int(round(np_r.centroid[0])), int(round(np_r.centroid[1]))
        if 0 <= cy < flbl.shape[0] and 0 <= cx < flbl.shape[1]:
            fid = int(flbl[cy, cx])
            if fid > 0 and (dist[cy, cx] / radii[fid]) > frac:
                cnf_fibers.add(fid)
    return 100.0 * len(cnf_fibers) / len(f_ids)


def process_one_biopsy(sid: str, pub_row: dict) -> dict:
    rgb = tifffile.imread(str(DS_H / f"{sid}_ROI.tiff"))[:, :, :3]
    um_per_px = math.sqrt(float(pub_row["roi_area_um2"]) / (rgb.shape[0] * rgb.shape[1]))

    f_sf = np.load(OV_DIR / f"{sid}_sciefig_he_v1_v130.npz")["labels"].astype(np.int32)
    f_sf_nf = np.load(OV_DIR / f"{sid}_sciefig_he_v1.npz")["labels"].astype(np.int32)
    f_cp = np.load(OV_DIR / f"{sid}_cpsam_default.npz")["labels"].astype(np.int32)
    f_mp = np.load(OV_DIR / f"{sid}_myopath_cpsam.npz")["labels"].astype(np.int32)

    f_mp_ff, mp_voids_excl = apply_fat_void_filter(f_mp, rgb)
    m_sf = compute_fiber_metrics(f_sf, um_per_px)
    m_sf_nf = compute_fiber_metrics(f_sf_nf, um_per_px)
    m_cp = compute_fiber_metrics(f_cp, um_per_px)
    m_mp = compute_fiber_metrics(f_mp, um_per_px)
    m_mp_ff = compute_fiber_metrics(f_mp_ff, um_per_px)

    t0 = time.perf_counter()
    nres = count_nuclei(rgb, stain="he", method="he_refined", diameter_px=14.0, min_area_px=10, max_area_px=800)
    nlbl = nres["labels"].astype(np.int32)
    nuc_elapsed = time.perf_counter() - t0
    n_total_nuclei = int(len(nres["nuclei"]))

    def _cnf(flbl):
        ms = classify_fiber_nuclei(flbl, nlbl, peripheral_fraction=0.20)["summary"]
        return round(100.0 * ms["centrally_nucleated_fibers"] / max(ms["included_fibers"], 1), 3), ms

    cnf_sf, ms_sf = _cnf(f_sf)
    cnf_cp, _ = _cnf(f_cp)
    cnf_mp, _ = _cnf(f_mp)
    cnf_mp_ff, _ = _cnf(f_mp_ff)
    cnf_nc = round(naive_centroid_cnf(f_sf, nlbl, 0.20), 3)

    return {
        "sample_id": sid,
        "um_per_px": round(um_per_px, 6),
        "pub_fiber_count": int(float(pub_row["muscle_fibers_count"])),
        "pub_median_csa_um2": round(float(pub_row["fiber_median_um2"]), 1),
        "pub_mean_csa_um2": round(float(pub_row["fiber_mean_area_um2"]), 1),
        "pub_fiber_cv": round(float(pub_row["fiber_cv"]), 4),
        "pub_fat_pct": round(float(pub_row["fat_area_pct"]), 2),
        "pub_fibrosis_pct": round(float(pub_row["fibrosis_pct"]), 2),
        "pub_central_ratio": float(pub_row["central_ratio"]),
        "pub_nci": float(pub_row["nuclear_centralization_index"]),
        "pub_nonmuscle_pct": round(float(pub_row["fat_area_pct"]) + float(pub_row["fibrosis_pct"]), 2),
        "nuc_elapsed_s": round(nuc_elapsed, 2),
        "total_nuclei_he_refined": n_total_nuclei,
        "mp_fat_voids_excluded": int(mp_voids_excl),
        "fiber_metrics": {
            "cpsam_default": m_cp,
            "myopath_groovy": m_mp,
            "myopath_groovy_fatfilter": m_mp_ff,
            "sciefig_nofilter": m_sf_nf,
            "sciefig_v130": m_sf,
        },
        "cnf_metrics": {
            "cpsam_default_cnf": cnf_cp,
            "naive_centroid_cnf": cnf_nc,
            "myopath_groovy_cnf": cnf_mp,
            "myopath_groovy_fatfilter_cnf": cnf_mp_ff,
            "sciefig_v130_cnf": cnf_sf,
            "sf_included_fibers": int(ms_sf["included_fibers"]),
            "sf_central_nuclei": int(ms_sf["central_nuclei"]),
            "sf_peripheral_nuclei": int(ms_sf["peripheral_nuclei"]),
            "sf_uncertain_nuclei": int(ms_sf["uncertain_nuclei"]),
        },
    }


def main() -> None:
    pub_map = {}
    with (DS_H / "dystrophy_analysis_summary.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if float(r["roi_area_um2"]) > 2e6:
                pub_map[r["sample_id"]] = r

    avail = sorted(
        sid for sid in pub_map
        if (DS_H / f"{sid}_ROI.tiff").exists()
        and (OV_DIR / f"{sid}_sciefig_he_v1_v130.npz").exists()
        and (OV_DIR / f"{sid}_cpsam_default.npz").exists()
        and (OV_DIR / f"{sid}_myopath_cpsam.npz").exists()
    )
    print(f"[Huashan67 Full-Cohort Nuclei & 5-Arm Stats] Processing {len(avail)} biopsies across 6 CPU threads...", flush=True)

    recs = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(process_one_biopsy, sid, pub_map[sid]): sid for sid in avail}
        for done_i, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            recs.append(r)
            if done_i % 10 == 0 or done_i == len(avail):
                print(f"  completed {done_i}/{len(avail)} (last={r['sample_id']} SF_CNF={r['cnf_metrics']['sciefig_v130_cnf']:.1f}% [{r['nuc_elapsed_s']}s])", flush=True)

    recs.sort(key=lambda x: x["sample_id"])
    n = len(recs)
    pub_cv = np.array([r["pub_fiber_cv"] for r in recs])
    pub_med = np.array([r["pub_median_csa_um2"] for r in recs])
    pub_cnt = np.array([r["pub_fiber_count"] for r in recs])
    pub_cen = np.array([r["pub_central_ratio"] for r in recs])
    pub_nci = np.array([r["pub_nci"] for r in recs])

    # Unbiased full-cohort tertiles by published fiber_cv (covering 100% of biopsies, zero skipping!)
    q33, q67 = np.percentile(pub_cv, [33.333, 66.667])
    low_m = pub_cv <= q33
    mid_m = (pub_cv > q33) & (pub_cv <= q67)
    high_m = pub_cv > q67
    print(f"\n=== FULL COHORT (n={n}) PUB FIBER_CV TERTILES: cutoffs={q33:.3f}, {q67:.3f} | counts={[int(low_m.sum()), int(mid_m.sum()), int(high_m.sum())]} ===", flush=True)

    fiber_summary = {}
    print(f"\n=== FIBER MORPHOMETRY SUMMARY (ALL n={n} CLINICAL HUMAN H&E BIOPSIES) ===")
    for arm in ["cpsam_default", "myopath_groovy", "myopath_groovy_fatfilter", "sciefig_nofilter", "sciefig_v130"]:
        sh = np.array([r["fiber_metrics"][arm]["sub250_pct"] for r in recs])
        cnt = np.array([r["fiber_metrics"][arm]["count_valid"] for r in recs])
        med = np.array([r["fiber_metrics"][arm]["median_csa_um2"] for r in recs])
        cv = np.array([r["fiber_metrics"][arm]["fiber_cv"] for r in recs])
        qc = int(np.sum((cnt >= 50) & (sh < 3.0)))
        r_cv, p_cv = stats.pearsonr(cv, pub_cv)
        r_med, p_med = stats.pearsonr(med, pub_med)
        r_cnt, p_cnt = stats.pearsonr(cnt, pub_cnt)
        rho_cv, _ = stats.spearmanr(cv, pub_cv)
        mae_med = float(np.mean(np.abs(med - pub_med)))
        fiber_summary[arm] = {
            "n_biopsies": n, "total_valid_fibers": int(cnt.sum()),
            "qc_pass": qc, "qc_pass_pct": round(100.0 * qc / n, 1),
            "mean_sub250_pct": round(float(sh.mean()), 2), "median_sub250_pct": round(float(np.median(sh)), 2),
            "cv_pearson_r": round(float(r_cv), 4), "cv_pearson_p": float(p_cv), "cv_spearman_rho": round(float(rho_cv), 4),
            "med_csa_pearson_r": round(float(r_med), 4), "med_csa_pearson_p": float(p_med),
            "med_csa_mae_um2": round(mae_med, 1),
            "count_pearson_r": round(float(r_cnt), 4), "count_pearson_p": float(p_cnt),
        }
        print(f"  {arm:26s} | QC {qc:2d}/{n} ({100*qc/n:5.1f}%) | Shards {sh.mean():5.2f}% | MedCSA r={r_med:.3f} (MAE {mae_med:5.1f}) | CV r={r_cv:.3f} (rho={rho_cv:.3f}) | N r={r_cnt:.3f}")

    # Paired Wilcoxon shard comparisons on full cohort
    sh_sf = np.array([r["fiber_metrics"]["sciefig_v130"]["sub250_pct"] for r in recs])
    sh_mp = np.array([r["fiber_metrics"]["myopath_groovy"]["sub250_pct"] for r in recs])
    sh_mpff = np.array([r["fiber_metrics"]["myopath_groovy_fatfilter"]["sub250_pct"] for r in recs])
    sh_cp = np.array([r["fiber_metrics"]["cpsam_default"]["sub250_pct"] for r in recs])
    p_sh_mp = float(stats.wilcoxon(sh_mp, sh_sf).pvalue)
    p_sh_mpff = float(stats.wilcoxon(sh_mpff, sh_sf).pvalue)
    p_sh_cp = float(stats.wilcoxon(sh_cp, sh_sf).pvalue)
    print(f"  Paired Wilcoxon shards (n={n}): SF vs MyoPath Groovy P={p_sh_mp:.2e} | vs MyoPath+FatFilter P={p_sh_mpff:.2e} | vs CP-SAM P={p_sh_cp:.2e}")

    # CNF summary across FULL cohort + tertiles of published fiber_cv (unbiased, 100% of biopsies!)
    cnf_summary = {}
    print(f"\n=== H&E CENTRAL NUCLEATION SUMMARY (ALL n={n} BIOPSIES; total nuclei={sum(r['total_nuclei_he_refined'] for r in recs):,}) ===")
    for arm in ["cpsam_default_cnf", "naive_centroid_cnf", "myopath_groovy_cnf", "myopath_groovy_fatfilter_cnf", "sciefig_v130_cnf"]:
        v = np.array([r["cnf_metrics"][arm] for r in recs])
        rc, prc = stats.pearsonr(v, pub_cen)
        rhoc, prhoc = stats.spearmanr(v, pub_cen)
        rn, prn = stats.pearsonr(v, pub_nci)
        rhon, _ = stats.spearmanr(v, pub_nci)
        # Low vs High tertile of dystrophy_score (unbiased full-cohort stratification)
        u_hl, p_hl = stats.mannwhitneyu(v[high_m], v[low_m], alternative="two-sided")
        auc_hl = float(u_hl / (high_m.sum() * low_m.sum()))
        # Kruskal-Wallis across all 3 tertiles
        kw_h, kw_p = stats.kruskal(v[low_m], v[mid_m], v[high_m])
        cnf_summary[arm] = {
            "n_biopsies": n,
            "all_mean": round(float(v.mean()), 2), "all_median": round(float(np.median(v)), 2),
            "t1_low_mean": round(float(v[low_m].mean()), 2), "t1_low_sd": round(float(v[low_m].std(ddof=1)), 2), "t1_low_med": round(float(np.median(v[low_m])), 2),
            "t2_mid_mean": round(float(v[mid_m].mean()), 2), "t2_mid_sd": round(float(v[mid_m].std(ddof=1)), 2),
            "t3_high_mean": round(float(v[high_m].mean()), 2), "t3_high_sd": round(float(v[high_m].std(ddof=1)), 2),
            "fold_t3_vs_t1": round(float(v[high_m].mean() / max(v[low_m].mean(), 1e-6)), 2),
            "auroc_t3_vs_t1": round(auc_hl, 4), "mwu_p_t3_vs_t1": float(p_hl),
            "kruskal_p_3tertiles": float(kw_p),
            "r_pub_cen": round(float(rc), 4), "p_pub_cen": float(prc), "rho_pub_cen": round(float(rhoc), 4),
            "r_pub_nci": round(float(rn), 4), "p_pub_nci": float(prn), "rho_pub_nci": round(float(rhon), 4),
        }
        print(f"  {arm:28s} | T1 {v[low_m].mean():5.2f}% -> T2 {v[mid_m].mean():5.2f}% -> T3 {v[high_m].mean():5.2f}% ({v[high_m].mean()/max(v[low_m].mean(),1e-6):4.2f}x, AUC={auc_hl:.3f}, KW P={kw_p:.2e}) | r_Cen={rc:.3f} (rho={rhoc:.3f}) | r_NCI={rn:.3f}")

    out_bundle = {
        "n_biopsies": n,
        "total_nuclei_he_refined": int(sum(r["total_nuclei_he_refined"] for r in recs)),
        "median_nuc_elapsed_s": round(float(np.median([r["nuc_elapsed_s"] for r in recs])), 2),
        "tertile_cutoffs_pub_cv": [round(float(q33), 4), round(float(q67), 4)],
        "tertile_counts": [int(low_m.sum()), int(mid_m.sum()), int(high_m.sum())],
        "paired_shard_wilcoxon_p": {"vs_myopath_groovy": p_sh_mp, "vs_myopath_fatfilter": p_sh_mpff, "vs_cpsam_default": p_sh_cp},
        "fiber_summary": fiber_summary,
        "cnf_summary": cnf_summary,
        "per_biopsy": recs,
    }
    out_p = OUT_DIR / "huashan67_full_cohort_summary.json"
    out_p.write_text(json.dumps(out_bundle, indent=2), encoding="utf-8")
    print(f"\n[SAVED] {out_p}", flush=True)


if __name__ == "__main__":
    main()
