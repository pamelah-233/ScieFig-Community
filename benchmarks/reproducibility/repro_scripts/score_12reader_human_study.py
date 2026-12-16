"""Score the complete 12-reader blinded audit, 12-reader paired timing (24 runs),
AND 9-reader hand-traced polygon human-vs-human baseline vs ScieFig consensus!

Inputs (read-only):
  - ./human_study_raw
    - ScieFig_V3_轻量盲法审错与计时记录表{1,2,3}.xlsx (R1-R3)
    - R{4,5,6,8,9,10,11,13,14}_审错与计时记录表.xlsx (9 new readers with hand-traced polygons!)
    - timing_images/{TIMING_01_HE.tif, TIMING_02_Laminin.tif}
  - ./

Outputs (saved to v5/source_data/human_study_12readers/):
  - human_study_12readers_summary.json
"""
from __future__ import annotations
import os

import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import init_sciefig_readonly

init_sciefig_readonly()

import cv2
import numpy as np
import tifffile
from scipy import stats
from scipy.optimize import linear_sum_assignment

from core.image_analysis.cellpose_backend import cellpose_device_scope, run_cellpose_labels
from core.image_analysis.he_fiber_area import HE_FIBER_METHOD_BOUNDARY, analyze_he_fiber_area

KIT = Path(os.environ.get("SCIEFIG_HUMAN_STUDY_DIR", "./human_study_raw"))
KEY_P = Path(os.environ.get("SCIEFIG_AUDIT_KEY", str(KIT / "audit_key.json")))
OUT_DIR = Path(os.environ.get("SCIEFIG_REPRO_DIR", "."))
OUT_DIR.mkdir(parents=True, exist_ok=True)


def read_xlsx(p: Path) -> dict[str, list[list[str]]]:
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    out = {}
    with zipfile.ZipFile(p) as z:
        ss = []
        if "xl/sharedStrings.xml" in z.namelist():
            r = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in r.findall("a:si", ns):
                ss.append("".join(t.text or "" for t in si.findall(".//a:t", ns)))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [s.attrib["name"] for s in wb.findall(".//a:sheet", ns)]
        for i, sname in enumerate(sheets, 1):
            sp = f"xl/worksheets/sheet{i}.xml"
            if sp not in z.namelist():
                continue
            sr = ET.fromstring(z.read(sp))
            rows = []
            for row in sr.findall(".//a:row", ns):
                vals = []
                for c in row.findall("a:c", ns):
                    t = c.attrib.get("t")
                    if t == "inlineStr":
                        vals.append("".join(x.text or "" for x in c.findall(".//a:t", ns)))
                    else:
                        v = c.find("a:v", ns)
                        if v is None:
                            vals.append("")
                        elif t == "s":
                            vals.append(ss[int(v.text)])
                        else:
                            vals.append(v.text)
                if any(v.strip() for v in vals):
                    rows.append(vals)
            out[sname] = rows
    return out


def icc_2_1(mat: np.ndarray) -> float:
    """Two-way random, single-measure absolute agreement ICC(2,1) for (n_targets, k_raters)."""
    n, k = mat.shape
    grand = mat.mean()
    row_m = mat.mean(axis=1, keepdims=True)
    col_m = mat.mean(axis=0, keepdims=True)
    msr = k * np.sum((row_m - grand) ** 2) / (n - 1)
    msc = n * np.sum((col_m - grand) ** 2) / (k - 1)
    mse = np.sum((mat - row_m - col_m + grand) ** 2) / ((n - 1) * (k - 1))
    return float((msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n))


def strip_border(lbl: np.ndarray) -> np.ndarray:
    b = set(np.unique(lbl[0, :])) | set(np.unique(lbl[-1, :])) | set(np.unique(lbl[:, 0])) | set(np.unique(lbl[:, -1]))
    b.discard(0)
    if not b:
        return lbl
    out = lbl.copy()
    out[np.isin(out, list(b))] = 0
    return out


def match_f1(lbl_a: np.ndarray, lbl_b: np.ndarray, iou_thr: float = 0.5) -> dict:
    a_ids = np.unique(lbl_a); a_ids = a_ids[a_ids > 0]
    b_ids = np.unique(lbl_b); b_ids = b_ids[b_ids > 0]
    if len(a_ids) == 0 or len(b_ids) == 0:
        return {"f1": 0.0, "tp": 0, "n_a": int(len(a_ids)), "n_b": int(len(b_ids)), "mean_iou": 0.0}
    a_map = {int(v): i for i, v in enumerate(a_ids)}
    b_map = {int(v): j for j, v in enumerate(b_ids)}
    a_areas = np.bincount(lbl_a.ravel())[a_ids].astype(np.float64)
    b_areas = np.bincount(lbl_b.ravel())[b_ids].astype(np.float64)
    ov = (lbl_a > 0) & (lbl_b > 0)
    if not np.any(ov):
        return {"f1": 0.0, "tp": 0, "n_a": int(len(a_ids)), "n_b": int(len(b_ids)), "mean_iou": 0.0}
    stride = int(lbl_b.max()) + 1
    codes = lbl_a[ov].astype(np.int64) * stride + lbl_b[ov].astype(np.int64)
    uniq, cnts = np.unique(codes, return_counts=True)
    iou = np.zeros((len(a_ids), len(b_ids)), dtype=np.float64)
    for code, cnt in zip(uniq, cnts):
        ai = a_map[int(code // stride)]; bj = b_map[int(code % stride)]
        u = a_areas[ai] + b_areas[bj] - cnt
        if u > 0:
            iou[ai, bj] = cnt / u
    ri, ci = linear_sum_assignment(-iou)
    matched = [iou[r, c] for r, c in zip(ri, ci) if iou[r, c] >= iou_thr]
    tp = len(matched)
    f1 = 2.0 * tp / (len(a_ids) + len(b_ids))
    return {"f1": round(f1, 4), "tp": tp, "n_a": int(len(a_ids)), "n_b": int(len(b_ids)),
            "mean_iou": round(float(np.mean(matched)), 4) if matched else 0.0}


def polygons_to_label_mask(polys: list[list[list[float]]], shape: tuple[int, int]) -> np.ndarray:
    lbl = np.zeros(shape, dtype=np.int32)
    for idx, pts in enumerate(polys, 1):
        arr = np.round(np.asarray(pts, dtype=np.float64)).astype(np.int32)
        if len(arr) >= 3:
            cv2.fillPoly(lbl, [arr.reshape(-1, 1, 2)], idx)
    return lbl


def build_instance_consensus(reader_masks: list[np.ndarray], min_votes: int = 4, iou_thr: float = 0.5) -> np.ndarray:
    """True instance-level majority consensus (>=min_votes of K readers agree at IoU>=0.5) with zero merging."""
    # Collect all individual reader instances as (reader_idx, binary_mask, bbox)
    clusters: list[list[tuple[int, np.ndarray]]] = []
    cluster_reps: list[np.ndarray] = []
    for r_i, m in enumerate(reader_masks):
        ids = np.unique(m); ids = ids[ids > 0]
        for oid in ids:
            bm = m == oid
            if bm.sum() < 40:
                continue
            best_c, best_iou = -1, 0.0
            for ci, rep in enumerate(cluster_reps):
                if any(x[0] == r_i for x in clusters[ci]):
                    continue
                inter = int(np.count_nonzero(bm & rep))
                if inter == 0:
                    continue
                u = int(np.count_nonzero(bm | rep))
                iv = inter / u if u > 0 else 0.0
                if iv > best_iou:
                    best_iou, best_c = iv, ci
            if best_iou >= iou_thr and best_c >= 0:
                clusters[best_c].append((r_i, bm))
                # Update representative to pixel majority within cluster
                st = np.sum([x[1].astype(np.uint8) for x in clusters[best_c]], axis=0)
                cluster_reps[best_c] = st >= (len(clusters[best_c]) / 2.0)
            else:
                clusters.append([(r_i, bm)])
                cluster_reps.append(bm)
    out = np.zeros(reader_masks[0].shape, dtype=np.int32)
    nxt = 1
    # Sort largest clusters first so consensus pixels stay clean
    for cl in sorted(clusters, key=lambda c: len(c), reverse=True):
        if len(cl) >= min_votes:
            st = np.sum([x[1].astype(np.uint8) for x in cl], axis=0)
            bm = (st >= (len(cl) / 2.0)) & (out == 0)
            if bm.sum() >= 40:
                out[bm] = nxt
                nxt += 1
    return out


def main() -> None:
    bkey = json.loads(KEY_P.read_text(encoding="utf-8"))["audit_key"]
    key_map = {(r["crop_id"], r["method_code"]): r for r in bkey}
    overlay_order = [(r["crop_id"], r["method_code"]) for r in bkey]

    reader_files = [
        ("R1", KIT / "ScieFig_V3_轻量盲法审错与计时记录表1.xlsx"),
        ("R2", KIT / "ScieFig_V3_轻量盲法审错与计时记录表2.xlsx"),
        ("R3", KIT / "ScieFig_V3_轻量盲法审错与计时记录表3.xlsx"),
        ("R4", KIT / "R4_审错与计时记录表.xlsx"),
        ("R5", KIT / "R5_审错与计时记录表.xlsx"),
        ("R6", KIT / "R6_审错与计时记录表.xlsx"),
        ("R8", KIT / "R8_审错与计时记录表.xlsx"),
        ("R9", KIT / "R9_审错与计时记录表.xlsx"),
        ("R10", KIT / "R10_审错与计时记录表.xlsx"),
        ("R11", KIT / "R11_审错与计时记录表.xlsx"),
        ("R13", KIT / "R13_审错与计时记录表.xlsx"),
        ("R14", KIT / "R14_审错与计时记录表.xlsx"),
    ]

    # 1. Blinded Audit (10 readers x 18 overlays = 180 reviews)
    audit_rows = []
    f1_mat = np.zeros((18, len(reader_files)), dtype=np.float64)
    q_mat = np.zeros((18, len(reader_files)), dtype=np.float64)

    # 2. Timing (10 readers x 2 images = 20 paired runs)
    timing_rows = []
    # 3. Hand-traced polygons (9 readers R4..R14 x 2 images)
    poly_data = {"TIMING_01_HE.tif": {}, "TIMING_02_Laminin.tif": {}}

    for r_idx, (rid, fpath) in enumerate(reader_files):
        wb = read_xlsx(fpath)
        s1 = wb["1_盲法打点审错(约15分钟)"]
        for row in s1[2:]:
            if len(row) < 9 or not row[0].startswith("CROP_"):
                continue
            cid, mc = row[0].strip(), row[1].strip()
            kr = key_map[(cid, mc)]
            n_det = int(float(row[3]))
            fp_raw = int(float(row[4]))
            fn = int(float(row[5]))
            mrg = int(float(row[6]))
            spl = int(float(row[7]))
            qual = float(row[8])
            fp_eff = min(fp_raw, n_det)
            tp = max(n_det - fp_eff, 0)
            prec = tp / n_det if n_det > 0 else 0.0
            rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            ov_i = overlay_order.index((cid, mc))
            f1_mat[ov_i, r_idx] = f1
            q_mat[ov_i, r_idx] = qual
            audit_rows.append({
                "reader": rid, "crop_id": cid, "method_code": mc,
                "modality": kr["modality"], "true_method": kr["true_method"],
                "n_det": n_det, "fp_raw": fp_raw, "fp_eff": fp_eff, "fn": fn,
                "merge": mrg, "split": spl, "quality": qual, "f1": round(f1, 4),
            })

        s2 = wb["2_两图手描计时"]
        for row in s2[2:4]:
            img_name = row[0].strip()
            mod = row[1].strip()
            um_px = float(row[2])
            grp = row[3].strip()
            n_fib = int(float(row[4])) if row[4] else None
            mean_csa = float(row[5]) if row[5] else None
            t_manual = float(row[6])
            t_cpu = float(row[7])
            t_gpu = float(row[8])
            timing_rows.append({
                "reader": rid, "image": img_name, "modality": mod, "um_per_px": um_px,
                "manual_protocol": grp, "manual_count": n_fib, "manual_mean_csa_um2": mean_csa,
                "manual_s": round(t_manual, 2), "sciefig_cpu_s": round(t_cpu, 2), "sciefig_gpu_s": round(t_gpu, 2),
                "speedup_gpu": round(t_manual / t_gpu, 2), "speedup_cpu": round(t_manual / t_cpu, 2),
            })

        # Parse polygon rows (if present: rows after header where col 0 is TIMING_01_HE.tif or TIMING_02_Laminin.tif and col 6 starts with '[[')
        for row in s2[4:]:
            if len(row) >= 7 and row[0].strip() in poly_data and row[6].strip().startswith("[["):
                poly_data[row[0].strip()].setdefault(rid, []).append(json.loads(row[6].strip()))

    # Summarize 12-reader blinded audit
    icc_f1 = icc_2_1(f1_mat)
    icc_q = icc_2_1(q_mat)
    print(f"=== 12-READER BLINDED AUDIT (n=12 readers x 18 overlays = {len(audit_rows)} reviews) ===")
    print(f"  Inter-reader ICC(2,1): F1 = {icc_f1:.4f} | Quality = {icc_q:.4f}")
    he_audit = {}
    for tm in ["CellposeSAM_Default", "MyoPath_2026", "ScieFig_HE_v1"]:
        sub = [r for r in audit_rows if r["modality"] == "H&E" and r["true_method"] == tm]
        f1s = [r["f1"] for r in sub]; qs = [r["quality"] for r in sub]
        he_audit[tm] = {"n_reviews": len(sub), "f1_mean": round(float(np.mean(f1s)), 4), "f1_sd": round(float(np.std(f1s, ddof=1)), 4),
                        "q_mean": round(float(np.mean(qs)), 2), "q_sd": round(float(np.std(qs, ddof=1)), 2)}
        print(f"  H&E {tm:22s}: F1 = {np.mean(f1s):.3f} ± {np.std(f1s,ddof=1):.3f} | Q = {np.mean(qs):.2f} ± {np.std(qs,ddof=1):.2f} (n={len(sub)})")
    # Paired reader-level Wilcoxon on H&E: ScieFig vs CP-SAM & vs MyoPath
    sf_he_r = [np.mean([r["f1"] for r in audit_rows if r["reader"] == rid and r["modality"] == "H&E" and r["true_method"] == "ScieFig_HE_v1"]) for rid, _ in reader_files]
    cp_he_r = [np.mean([r["f1"] for r in audit_rows if r["reader"] == rid and r["modality"] == "H&E" and r["true_method"] == "CellposeSAM_Default"]) for rid, _ in reader_files]
    mp_he_r = [np.mean([r["f1"] for r in audit_rows if r["reader"] == rid and r["modality"] == "H&E" and r["true_method"] == "MyoPath_2026"]) for rid, _ in reader_files]
    p_he_cp = float(stats.wilcoxon(sf_he_r, cp_he_r).pvalue)
    p_he_mp = float(stats.wilcoxon(sf_he_r, mp_he_r).pvalue)
    print(f"  Reader-level paired Wilcoxon H&E F1 (n=12): ScieFig vs CP-SAM P={p_he_cp:.4f} | ScieFig vs MyoPath P={p_he_mp:.4f}")

    lam_audit = {}
    for cid in ["CROP_06", "CROP_04", "CROP_05"]:
        lam_audit[cid] = {}
        for r_k in [r for r in bkey if r["crop_id"] == cid]:
            tm = r_k["true_method"]
            sub = [r for r in audit_rows if r["crop_id"] == cid and r["true_method"] == tm]
            f1s = [r["f1"] for r in sub]; qs = [r["quality"] for r in sub]
            lam_audit[cid][tm] = {"f1_mean": round(float(np.mean(f1s)), 4), "f1_sd": round(float(np.std(f1s, ddof=1)), 4),
                                  "q_mean": round(float(np.mean(qs)), 2), "q_sd": round(float(np.std(qs, ddof=1)), 2)}
            print(f"  Lam {cid} {tm:24s}: F1 = {np.mean(f1s):.3f} ± {np.std(f1s,ddof=1):.3f} | Q = {np.mean(qs):.2f} ± {np.std(qs,ddof=1):.2f}")

    # Summarize 12-reader paired timing (24 runs)
    print(f"\n=== 12-READER PAIRED TIMING (n=12 readers x 2 modalities = {len(timing_rows)} paired runs) ===")
    for mod in ["H&E", "Laminin", "ALL"]:
        sub = timing_rows if mod == "ALL" else [r for r in timing_rows if r["modality"] == mod]
        m_s = np.array([r["manual_s"] for r in sub])
        c_s = np.array([r["sciefig_cpu_s"] for r in sub])
        g_s = np.array([r["sciefig_gpu_s"] for r in sub])
        w_gpu = float(stats.wilcoxon(m_s, g_s).pvalue)
        w_cpu = float(stats.wilcoxon(m_s, c_s).pvalue)
        print(f"  {mod:8s} (n={len(sub):2d}): Manual {m_s.mean():6.1f}s (med {np.median(m_s):5.1f}s) | SF CPU {c_s.mean():5.1f}s ({m_s.mean()/c_s.mean():4.1f}x, P={w_cpu:.2e}) | SF GPU {g_s.mean():5.1f}s ({m_s.mean()/g_s.mean():4.1f}x, P={w_gpu:.2e}) | wins={int((g_s<m_s).sum())}/{len(sub)}")
    # Reader-level mean across 2 images (strict n=12 independent readers!)
    r_man = np.array([np.mean([r["manual_s"] for r in timing_rows if r["reader"] == rid]) for rid, _ in reader_files])
    r_cpu = np.array([np.mean([r["sciefig_cpu_s"] for r in timing_rows if r["reader"] == rid]) for rid, _ in reader_files])
    r_gpu = np.array([np.mean([r["sciefig_gpu_s"] for r in timing_rows if r["reader"] == rid]) for rid, _ in reader_files])
    p_r_gpu = float(stats.wilcoxon(r_man, r_gpu).pvalue)
    p_r_cpu = float(stats.wilcoxon(r_man, r_cpu).pvalue)
    print(f"  STRICT READER-LEVEL (n=12): Manual {r_man.mean():.1f}s vs SF GPU {r_gpu.mean():.1f}s ({r_man.mean()/r_gpu.mean():.2f}x, Wilcoxon P={p_r_gpu:.5f}, {int((r_gpu<r_man).sum())}/12 wins) | vs SF CPU {r_cpu.mean():.1f}s ({r_man.mean()/r_cpu.mean():.2f}x, P={p_r_cpu:.5f}, {int((r_cpu<r_man).sum())}/12 wins)")

    # 3. 9-READER HUMAN POLYGON CONSENSUS vs READER-VS-READER NOISE BAND vs SCIEFIG!
    print(f"\n=== 9-READER HAND-TRACED POLYGONS: READER-vs-READER BASELINE vs SCIEFIG ===")
    # Run ScieFig v1.3.0 on TIMING_01_HE.tif and TIMING_02_Laminin.tif
    he_img = tifffile.imread(str(KIT / "timing_images" / "TIMING_01_HE.tif"))[:, :, :3]
    lam_img = tifffile.imread(str(KIT / "timing_images" / "TIMING_02_Laminin.tif"))
    if lam_img.ndim == 3:
        lam_img = lam_img[..., 0]
    with cellpose_device_scope("cuda"):
        sf_he_lbl = np.asarray(analyze_he_fiber_area(
            he_img, {}, segmentation_method=HE_FIBER_METHOD_BOUNDARY,
            cellpose_diameter_px=72.0, min_area_px=80, max_area_px=0, filter_non_muscle=True
        )["he_fiber_labels"], dtype=np.int32)
        sf_he_d90 = np.asarray(analyze_he_fiber_area(
            he_img, {}, segmentation_method=HE_FIBER_METHOD_BOUNDARY,
            cellpose_diameter_px=90.0, min_area_px=80, max_area_px=0, filter_non_muscle=True
        )["he_fiber_labels"], dtype=np.int32)
        # On TIMING_02_Laminin.tif (768x768, 0.4599 um/px), run blind EDT + LamV1!
        from skimage.filters import threshold_otsu
        from scipy import ndimage as ndi
        from skimage.feature import peak_local_max
        sm = ndi.gaussian_filter(lam_img.astype(np.float32), 1.0)
        wall = sm > threshold_otsu(sm)
        edt = ndi.distance_transform_edt(~wall)
        pks = peak_local_max(edt, min_distance=12, labels=~wall)
        d_est = float(np.clip(2.0 * np.median(edt[tuple(pks.T)]), 48.0, 155.0)) if len(pks) else 90.0
        sf_lam_lbl, _ = run_cellpose_labels(lam_img, model="cyto3_laminin_final_v1", diameter=d_est, min_size=50)
        sf_lam_lbl = np.asarray(sf_lam_lbl, dtype=np.int32)

    poly_summary = {}
    for img_name, shape, um_px, sf_lbl_full in [
        ("TIMING_01_HE.tif", he_img.shape[:2], 0.339, sf_he_lbl),
        ("TIMING_02_Laminin.tif", lam_img.shape[:2], 0.4599, sf_lam_lbl),
    ]:
        rids_p = sorted(poly_data[img_name].keys())
        # Apply IDENTICAL interior-only rule (strip_border) to both human masks and ScieFig so border conventions match 1:1!
        r_masks = {rid: strip_border(polygons_to_label_mask(poly_data[img_name][rid], shape)) for rid in rids_p}
        r_csas = {}
        for rid, m in r_masks.items():
            cnts = np.bincount(m.ravel())[1:]; cnts = cnts[cnts > 0]
            r_csas[rid] = float(np.mean(cnts) * (um_px ** 2))
        min_v = (len(rids_p) // 2) + 1
        cons = build_instance_consensus(list(r_masks.values()), min_votes=min_v, iou_thr=0.5)
        c_cnts = np.bincount(cons.ravel())[1:]; c_cnts = c_cnts[c_cnts > 0]
        cons_csa = float(np.mean(c_cnts) * (um_px ** 2))

        sf_int = strip_border(sf_lbl_full)
        sf_cnts = np.bincount(sf_int.ravel())[1:]; sf_cnts = sf_cnts[sf_cnts > 0]
        sf_csa = float(np.mean(sf_cnts) * (um_px ** 2))

        # All 21 Reader-vs-Reader pairs
        rr_f1, rr_dcsa, rr_dcsa_pct = [], [], []
        for a, b in combinations(rids_p, 2):
            mf = match_f1(r_masks[a], r_masks[b], 0.5)
            rr_f1.append(mf["f1"])
            dc = abs(r_csas[a] - r_csas[b])
            rr_dcsa.append(dc)
            rr_dcsa_pct.append(100.0 * dc / (0.5 * (r_csas[a] + r_csas[b])))

        # Reader vs Consensus (7 readers)
        rc_f1 = [match_f1(r_masks[rid], cons, 0.5)["f1"] for rid in rids_p]
        rc_dcsa = [abs(r_csas[rid] - cons_csa) for rid in rids_p]

        # ScieFig vs each reader (7 pairs) AND ScieFig vs Consensus (both interior-matched!)
        sf_vs_r_f1_int = [match_f1(sf_int, r_masks[rid], 0.5)["f1"] for rid in rids_p]
        sf_vs_r_f1_full = [match_f1(sf_lbl_full, r_masks[rid], 0.5)["f1"] for rid in rids_p]
        sf_vs_cons_int = match_f1(sf_int, cons, 0.5)
        sf_vs_cons_full = match_f1(sf_lbl_full, cons, 0.5)
        sf_dcsa_cons = abs(sf_csa - cons_csa)
        sf_dcsa_cons_pct = 100.0 * sf_dcsa_cons / cons_csa

        print(f"\n  [{img_name}] {len(rids_p)} readers (interior-matched, min_votes={min_v}): {rids_p}")
        print(f"    Human counts: { {rid: int(len(np.unique(r_masks[rid]))-1) for rid in rids_p} } | Consensus N={int(cons.max())} | ScieFig interior N={int(len(sf_cnts))}")
        print(f"    Human mean CSA (um2): { {rid: round(v,1) for rid,v in r_csas.items()} } | Mean={np.mean(list(r_csas.values())):.1f}±{np.std(list(r_csas.values()),ddof=1):.1f} (CV={100*np.std(list(r_csas.values()),ddof=1)/np.mean(list(r_csas.values())):.1f}%) | Cons={cons_csa:.1f} | ScieFig={sf_csa:.1f}")
        print(f"    Reader-vs-Reader ({len(rr_f1)} pairs): F1 = {np.mean(rr_f1):.3f} ± {np.std(rr_f1,ddof=1):.3f} (range {min(rr_f1):.3f}–{max(rr_f1):.3f}) | |ΔCSA| = {np.mean(rr_dcsa):.1f} ± {np.std(rr_dcsa,ddof=1):.1f} um2 ({np.mean(rr_dcsa_pct):.1f}%, max {max(rr_dcsa):.1f})")
        print(f"    Reader-vs-Consensus (n={len(rids_p)}):   F1 = {np.mean(rc_f1):.3f} ± {np.std(rc_f1,ddof=1):.3f} | |ΔCSA| = {np.mean(rc_dcsa):.1f} ± {np.std(rc_dcsa,ddof=1):.1f} um2")
        print(f"    ScieFig-vs-Readers (n={len(rids_p)}):    F1 = {np.mean(sf_vs_r_f1_int):.3f} ± {np.std(sf_vs_r_f1_int,ddof=1):.3f}")
        print(f"    ScieFig-vs-Consensus:        F1 = {sf_vs_cons_int['f1']:.3f} (IoU={sf_vs_cons_int['mean_iou']:.3f}) | |ΔCSA| = {sf_dcsa_cons:.1f} um2 ({sf_dcsa_cons_pct:.1f}%)")

        poly_summary[img_name] = {
            "readers": rids_p,
            "human_counts": {rid: int(r_masks[rid].max()) for rid in rids_p},
            "human_mean_csa_um2": {rid: round(v, 1) for rid, v in r_csas.items()},
            "human_csa_mean": round(float(np.mean(list(r_csas.values()))), 1),
            "human_csa_sd": round(float(np.std(list(r_csas.values()), ddof=1)), 1),
            "human_csa_cv_pct": round(100.0 * float(np.std(list(r_csas.values()), ddof=1)) / float(np.mean(list(r_csas.values()))), 2),
            "consensus_count": int(cons.max()), "consensus_csa_um2": round(cons_csa, 1),
            "sciefig_interior_count": int(len(sf_cnts)), "sciefig_full_count": int(sf_lbl_full.max()),
            "sciefig_csa_um2": round(sf_csa, 1),
            "rr_f1_mean": round(float(np.mean(rr_f1)), 4), "rr_f1_sd": round(float(np.std(rr_f1, ddof=1)), 4),
            "rr_f1_min": round(float(min(rr_f1)), 4), "rr_f1_max": round(float(max(rr_f1)), 4),
            "rr_dcsa_mean_um2": round(float(np.mean(rr_dcsa)), 1), "rr_dcsa_sd_um2": round(float(np.std(rr_dcsa, ddof=1)), 1),
            "rr_dcsa_max_um2": round(float(max(rr_dcsa)), 1), "rr_dcsa_pct_mean": round(float(np.mean(rr_dcsa_pct)), 2),
            "rc_f1_mean": round(float(np.mean(rc_f1)), 4), "rc_dcsa_mean_um2": round(float(np.mean(rc_dcsa)), 1),
            "sf_vs_readers_f1_int_mean": round(float(np.mean(sf_vs_r_f1_int)), 4),
            "sf_vs_readers_f1_full_mean": round(float(np.mean(sf_vs_r_f1_full)), 4),
            "sf_vs_consensus_int": sf_vs_cons_int, "sf_vs_consensus_full": sf_vs_cons_full,
            "sf_vs_consensus_dcsa_um2": round(sf_dcsa_cons, 1), "sf_vs_consensus_dcsa_pct": round(sf_dcsa_cons_pct, 2),
        }

    out_bundle = {
        "n_readers_total": len(reader_files),
        "n_blinded_reviews": len(audit_rows),
        "icc_2_1_f1": round(icc_f1, 4),
        "icc_2_1_quality": round(icc_q, 4),
        "he_audit_summary": he_audit,
        "he_reader_wilcoxon_p": {"vs_cpsam": p_he_cp, "vs_myopath": p_he_mp},
        "lam_audit_summary": lam_audit,
        "timing_rows": timing_rows,
        "timing_reader_level": {
            "n_readers": len(reader_files),
            "manual_mean_s": round(float(r_man.mean()), 1), "manual_sd_s": round(float(r_man.std(ddof=1)), 1),
            "cpu_mean_s": round(float(r_cpu.mean()), 1), "cpu_sd_s": round(float(r_cpu.std(ddof=1)), 1),
            "gpu_mean_s": round(float(r_gpu.mean()), 1), "gpu_sd_s": round(float(r_gpu.std(ddof=1)), 1),
            "speedup_gpu": round(float(r_man.mean() / r_gpu.mean()), 2),
            "speedup_cpu": round(float(r_man.mean() / r_cpu.mean()), 2),
            "wilcoxon_p_gpu": p_r_gpu, "wilcoxon_p_cpu": p_r_cpu,
        },
        "polygon_human_baseline": poly_summary,
        "audit_rows": audit_rows,
    }
    out_p = OUT_DIR / "human_study_12readers_summary.json"
    out_p.write_text(json.dumps(out_bundle, indent=2), encoding="utf-8")
    print(f"\n[SAVED] {out_p}", flush=True)


if __name__ == "__main__":
    main()
