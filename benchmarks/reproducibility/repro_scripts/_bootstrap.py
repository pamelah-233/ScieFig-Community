"""Resolve the source checkout and external benchmark inputs."""
import os,sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SCIEFIG_ROOT", ".")).resolve()
STUDY = Path(os.environ.get("SCIEFIG_STUDY_DIR", str(HERE.parent / "study"))).resolve()
DATASETS_DIR = Path(os.environ.get("SCIEFIG_DATASETS_DIR", str(STUDY / "datasets")))
RESULTS_DIR = STUDY / "results"

def init_sciefig_readonly():
    sys.dont_write_bytecode = True
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    return ROOT
