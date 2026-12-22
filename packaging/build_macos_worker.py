"""Build a native Apple Silicon worker from an exact private model-vault checkout."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model-vault", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    vault = args.model_vault.resolve()
    target = args.output.resolve()
    if target.exists():
        p.error("Use a new output directory; existing workers will not be overwritten.")
    manifest = json.loads((vault/"manifests/assets.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        path = vault / entry["path"]
        if path.stat().st_size != entry["bytes"] or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            p.error(f"Invalid vault asset: {entry['path']}")
    target.mkdir(parents=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath",
                    str(target), "--workpath", str(target/"build"), str(root/"packaging/ScieFig-Cellpose-macOS.spec")],
                   check=True, env={**os.environ, "SCIEFIG_MODEL_VAULT": str(vault)})
    out = target / "ScieFig_Cellpose"
    notices = out / "THIRD_PARTY_LICENSES"
    subprocess.run([sys.executable, str(root/"packaging/collect_cellpose_licenses.py"), str(notices)], check=True)
    shutil.copytree(vault/"licenses", notices/"Models")
    for name in ["truefad_myotube.json", "truefad_source_rdf.yaml"]:
        shutil.copy2(vault/"models/truefad"/name, notices/"Models"/name)
    shutil.copy2(vault/"models/cellpose/sciefig/cyto3_laminin_final_v1.json", notices/"Models")
    print(out)


if __name__ == "__main__":
    main()
