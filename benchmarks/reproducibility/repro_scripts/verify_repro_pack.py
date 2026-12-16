#!/usr/bin/env python3
"""Verify integrity, SHA-256 hashes, and key statistical metrics directly from release_repro_pack/.
Usage:
    python verify_repro_pack.py --pack-dir ../release_repro_pack
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify ScieFig v1.3.0 reproducibility source data pack.")
    ap.add_argument("--pack-dir", type=Path, default=Path(__file__).resolve().parent.parent / "release_repro_pack")
    args = ap.parse_args()
    pack = args.pack_dir.resolve()

    # 1. Verify SHA256SUMS.txt
    sums_path = pack / "SHA256SUMS.txt"
    checked = 0
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, rel = line.split("  ", 1)
        fp = pack / rel
        assert fp.exists(), f"Missing file: {rel}"
        actual = sha256_file(fp)
        assert actual == expected, f"SHA-256 mismatch for {rel}"
        checked += 1
    print(f"[PASS] SHA256SUMS verified: {checked}/{checked} files intact.")

    # 2. Verify CSV == JSON parity & 100% source_path resolution
    csv_rows = list(csv.DictReader((pack / "master_benchmark_results.csv").open(encoding="utf-8")))
    json_obj = json.loads((pack / "master_benchmark_results.json").read_text(encoding="utf-8"))
    assert len(csv_rows) == json_obj["n_metrics"] == len(json_obj["metrics"]), "CSV/JSON metric count mismatch!"
    assert csv_rows == json_obj["metrics"] and len({r["metric_id"] for r in csv_rows}) == 103
    missing = [r["source_path"] for r in csv_rows if not (pack / r["source_path"]).is_file()]
    assert not missing, f"Unresolved source_path entries: {missing[:5]}"
    print(f"[PASS] Master metrics verified: {len(csv_rows)} locked metrics; 100% source_path resolved.")

    # 3. Spot-check headline figures directly from raw per-cohort JSONs
    h67 = json.loads((pack / "source_data" / "huashan67_full_cohort_summary.json").read_text(encoding="utf-8"))
    he01 = json.loads((pack / "source_data" / "he01_human_vs_sciefig_summary.json").read_text(encoding="utf-8"))
    hs12 = json.loads((pack / "source_data" / "human_study_12readers_summary.json").read_text(encoding="utf-8"))
    import statistics
    cases=h67["per_biopsy"]
    assert len(cases)==len({r["sample_id"] for r in cases})==67
    assert sum(r["total_nuclei_he_refined"] for r in cases)==175031
    assert statistics.median(r["nuc_elapsed_s"] for r in cases)==9.52
    assert len(hs12["audit_rows"])==216
    tf=json.loads((pack/"source_data/truefad_6fields.json").read_text())
    assert len(tf["per_image"])==6 and sum(r["sf_tubes"] for r in tf["per_image"])==235
    with (pack/"source_data/musc_per_fov.csv").open() as stream:
        mu=list(csv.DictReader(stream))
    assert len(mu)==23 and sum(int(r["n_cells"]) for r in mu)==7405
    print(f"[CHECK] HuashanMuscle n={h67['n_biopsies']} biopsies | total nuclei={h67['total_nuclei_he_refined']:,} | seq CPU median={h67['median_nuc_elapsed_s']:.2f} s")
    print(f"[CHECK] HE_M2806 manual={he01['human_manual']['total_nuclei']} clicks ({he01['human_manual']['elapsed_min']} min) | ScieFig central F1={he01['point_matching_15px']['central_auto_called']['f1']:.4f} | border PPV={he01['point_matching_15px']['qc_review_specificity']['pct_qc_from_boundary_noncentral']}%")
    print(f"[CHECK] 12-reader audit ICC(2,1)={hs12['icc_2_1_f1']:.3f} | reviews={hs12['n_blinded_reviews']}")
    print("[ALL VERIFICATION CHECKS PASSED]")


if __name__ == "__main__":
    main()
