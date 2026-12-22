# ScieFig macOS arm64 packaging

The macOS 1.3.0 build uses native Apple Silicon Python 3.12.14, PyQt6 6.11.0 and PyInstaller 6.22.3. Install `requirements.txt` and use the pinned application runtime in `macos-arm64-verified-runtime.json`. Keep the separate worker environment pinned to `requirements-cellpose-macos.txt`.

Restore the approved model files and matching manifest/notices into a versioned model-vault directory outside the public checkout. Restore the two Scratch `.npz` files into `resources/models/` as described in `../docs/GETTING_STARTED.md`. From the repository root, with separate application and worker environments, run:

```sh
.venv-worker/bin/python packaging/build_macos_worker.py --model-vault "$MODEL_VAULT" --output build/native-worker
.venv-app/bin/python packaging/build_macos.py --worker-dir build/native-worker/ScieFig_Cellpose --output dist/macos
codesign --verify --deep --strict dist/macos/ScieFig.app
```

Create the DMG from a new staging directory containing `ScieFig.app` and an `Applications` symlink. Mount it and install a copy before distributing. Test the actual app launch, normal close, model inference, project reopen and export. Native macOS Vision supplies local OCR; the Windows Tesseract runtime is not required. CPU and available Apple GPU (MPS) inference are selected by the worker. Intel builds require separate native x86_64 verification; this arm64 build is not an Intel build. Retain model notices and dependency licenses.

# ScieFig Windows packaging

Use PowerShell Core 7.6.4 or newer and Python 3.14. Install the application requirements, PyInstaller and Inno Setup 6. The Windows builder includes the root license, notices and dependency licenses. Keep private keys outside the source tree and all build artifacts.

Prepare the Cellpose worker and OCR runtime described below. From the repository root, run

```powershell
pwsh packaging/build_r10.ps1
```

Use `-SkipInstaller` to build only the PyInstaller directory. The builder embeds `resources/icons/sciefig_app_icon.ico` and includes lazy imports for czifile, nd2, openpyxl and tifffile. The Start menu help shortcut opens `resources/Getting_Started.txt` under the bundled resources directory.

## Release Checklist

### Bundled local style extraction (1.0.3)

`build_r10.ps1` collects `ui.local_style_extraction` (including its dynamically
loaded engine source), PyMuPDF and fontTools. It copies the complete local
Tesseract runtime, English traineddata and supplied license documentation from
`build/local_style_runtime/tesseract` into the frozen runtime. For a clean source
snapshot, pass `-StyleRuntimeDir <existing build/local_style_runtime>`.
No development Python cache, paper corpus or user images are packaged.
Review third-party terms before distribution.

### Bundled Cellpose (1.0.3 update)

Run `build_cellpose.ps1 -PythonPath <Cellpose Python> -ModelPath <local cyto3 weights> -NucleiModelPath <local nucleitorch_0 weights>` before `build_r10.ps1`.
The default worker uses CPU-only Torch 2.12.0 and the pinned dependencies in `requirements-cellpose-cpu-windows.txt`. Selecting GPU in ScieFig installs the separate NVIDIA runtime when needed.
Do not freeze with Python 3.12.0: its bytecode issue causes SciPy imports to fail in the executable.
The default worker is written to `dist/cellpose-cpu`, which `build_r10.ps1` includes with its licenses. `-RuntimeFlavor full` explicitly builds the CUDA worker for separate use.
`-CellposeDir` can point to the already built directory when packaging a clean source snapshot.
User machines need neither Python nor separate Cellpose model downloads. Restormer uses the bundled worker and an optional author-provided TorchScript checkpoint that users select locally. Six analysis weights are bundled in `cellpose/_internal/models/`: cyto3, nucleitorch_0, DAPI contour, HE tissue-boundary, Laminin membrane adaptations and TRUEFAD. The worker reports its actual model, computing device and parameters next to each output so exported results cannot silently claim another method.

### Release checks

Run the packaging and startup tests, verify the bundled resources and check the installer in a clean directory. Confirm that ScieFig opens a project, runs a measurement and exits normally.
