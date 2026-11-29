from pathlib import Path
from PyQt6.QtCore import QLibraryInfo
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

root = Path(SPECPATH).parent
datas = [(str(root / 'resources'), 'resources'), (str(root / 'config'), 'config')]
datas += [(str(root / name), '.') for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md')]
datas += [(str(root / 'LICENSES'), 'THIRD_PARTY_LICENSES/ScieFig-Models'),
          (str(root / 'docs/MODEL_LICENSE_REVIEW.md'), 'THIRD_PARTY_LICENSES/ScieFig-Models'),
          (str(root / 'docs/DEPENDENCY_SOURCES.json'), '.')]
for source in ('engine.py', 'preview.py'):
    # The existing engine binder checks these files before importing modules.
    datas.append((str(root / 'ui/local_style_extraction' / source), 'ui/local_style_extraction'))
qt_lib = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath))
binaries = [(str(qt_lib / 'libtiff.so.5'), 'PyQt6/Qt6/lib')]
datas.append((str(root / 'build/linux/qt-libtiff5/usr/share/doc/libtiff5/copyright'),
              'THIRD_PARTY_LICENSES/libtiff5'))
hidden = ['czifile', 'nd2', 'openpyxl', 'xlrd', 'tifffile',
                       'matplotlib.backends.backend_svg', 'matplotlib.backends.backend_pdf']
for package in ('nd2', 'openpyxl', 'pymupdf', 'fontTools', 'imagecodecs'):
    package_data, package_binaries, package_hidden = collect_all(package)
    datas += package_data
    binaries += package_binaries
    hidden += package_hidden
for package in ('pymupdf', 'fonttools'):
    datas += copy_metadata(package)
hidden += collect_submodules('core.image_analysis')
hidden += collect_submodules('ui.local_style_extraction')

a = Analysis([str(root / 'main.py')], pathex=[str(root)], binaries=binaries,
             datas=datas, hiddenimports=hidden, excludes=['pytest', 'tests', 'tkinter'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ScieFig',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ScieFig')
