#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -s):$(uname -m)" = Linux:x86_64
. /etc/os-release
test "$ID:$VERSION_ID" = ubuntu:24.04
app_python="$PWD/.venv/bin/python"
worker_python="$PWD/.venv-cellpose/bin/python"
models="$PWD/build/linux/models"
version=$("$app_python" -c 'from core.constants import SOFTWARE_VERSION; print(SOFTWARE_VERSION)')
package="$PWD/build/linux/deb"
output="$PWD/artifacts/linux"
test ! -e "$package"
mkdir -p "$package/DEBIAN" "$package/opt" "$package/usr/bin" "$output"

"$app_python" -m PyInstaller --noconfirm --distpath "$PWD/build/linux/app" \
  --workpath "$PWD/build/linux/app-work" packaging/ScieFig-Linux.spec
"$worker_python" -m PyInstaller --noconfirm --onedir --name ScieFig_Cellpose \
  --distpath "$PWD/build/linux/worker" --workpath "$PWD/build/linux/worker-work" \
  --specpath "$PWD/build/linux" --collect-all cellpose --copy-metadata cellpose --copy-metadata torch \
  --exclude-module pytest --exclude-module matplotlib --exclude-module pandas \
  --exclude-module IPython --exclude-module torchvision --exclude-module torchaudio \
  --exclude-module onnx --exclude-module onnxruntime \
  --add-data "$models/cyto3:models" --add-data "$models/nucleitorch_0:models" \
  --add-data "$PWD/packaging/models:models" packaging/cellpose_worker.py

mv build/linux/app/ScieFig "$package/opt/sciefig"
mv build/linux/worker/ScieFig_Cellpose "$package/opt/sciefig/cellpose"
"$worker_python" packaging/collect_cellpose_licenses.py "$package/opt/sciefig/cellpose/THIRD_PARTY_LICENSES"
ln -s /opt/sciefig/ScieFig "$package/usr/bin/sciefig"

install -Dm644 resources/icons/sciefig_app_icon.png "$package/usr/share/icons/hicolor/512x512/apps/sciefig.png"
install -Dm644 LICENSE "$package/usr/share/doc/sciefig/copyright"
install -d "$package/usr/share/applications" "$package/usr/share/mime/packages"
cat > "$package/usr/share/applications/com.sciefig.desktop.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=ScieFig
Exec=sciefig %f
Icon=sciefig
Terminal=false
Categories=Science;Education;
MimeType=application/x-sciefig-project;
EOF
cat > "$package/usr/share/mime/packages/sciefig.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-sciefig-project">
    <comment>ScieFig Project</comment>
    <glob pattern="*.sfig"/>
  </mime-type>
</mime-info>
EOF
cat > "$package/DEBIAN/control" <<EOF
Package: sciefig
Version: $version
Architecture: amd64
Maintainer: ScieFig contributors <pamelah-233@users.noreply.github.com>
Depends: libegl1, libgl1, libglib2.0-0t64 | libglib2.0-0, libdbus-1-3, libfontconfig1, libfreetype6, libxcb1, libxcb-cursor0, libxcb-glx0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render0, libxcb-render-util0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-xfixes0, libxcb-xkb1, libxkbcommon-x11-0, libxkbcommon0, libx11-xcb1, libxext6, libxrender1, libsm6, libice6, fontconfig, fonts-noto-core, fonts-noto-cjk, tesseract-ocr, tesseract-ocr-eng, libdeflate0, libjbig0, libjpeg-turbo8 | libjpeg8, liblzma5, libwebp7, libzstd1, zlib1g, shared-mime-info
Section: science
Priority: optional
Description: ScieFig scientific figure and assay workstation (CPU)
 Provides local project editing, image measurements and offline CPU models.
EOF
dpkg-deb --root-owner-group --threads-max=4 -Zzstd --build "$package" "$output/ScieFig_${version}_Ubuntu_amd64_CPU.deb"
