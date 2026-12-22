"""Freeze the arm64 worker from the separately restored, versioned model vault."""
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata
root = Path(SPECPATH).parent
vault = Path(os.environ["SCIEFIG_MODEL_VAULT"]) / "models"
names = ["cellpose/stock/cyto3", "cellpose/stock/nucleitorch_0",
         "cellpose/sciefig/cyto3_dapi_reviewed_v1", "cellpose/sciefig/cyto3_he_fiber_boundary_v1",
         "cellpose/sciefig/cyto3_laminin_final_v1", "truefad/truefad_myotube.pt"]

datas = [(str(vault / name), "models") for name in names]
more, binaries, hidden = collect_all("cellpose")
datas += more + copy_metadata("cellpose") + copy_metadata("torch")
a = Analysis([str(root / "packaging/cellpose_worker.py")], pathex=[str(root/"packaging")],
             binaries=binaries, datas=datas, hiddenimports=hidden + ["restormer_worker", "truefad_model"],
             excludes=["pytest", "matplotlib", "pandas", "IPython", "torchvision", "torchaudio", "onnx", "onnxruntime"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ScieFig_Cellpose", strip=False,
          upx=False, console=True, target_arch="arm64")
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ScieFig_Cellpose")
