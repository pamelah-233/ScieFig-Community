#!/usr/bin/env bash
set -euo pipefail
artifact=$1
. /etc/os-release
printf 'Verifying on %s (%s)\n' "$PRETTY_NAME" "$(uname -m)"
export DEBIAN_FRONTEND=noninteractive
if ! apt-get update -qq; then
  case "$VERSION_ID" in
    24.10|25.04|25.10)
      sed -Ei 's@https?://(archive|security)\.ubuntu\.com/ubuntu@http://old-releases.ubuntu.com/ubuntu@g' \
        /etc/apt/sources.list.d/ubuntu.sources
      apt-get -o Acquire::Check-Valid-Until=false update -qq
      ;;
    *) exit 1 ;;
  esac
fi
apt-get install -y --no-install-recommends xvfb xauth python3-numpy desktop-file-utils "$artifact"
test "$(dpkg-query -W -f='${Architecture}:${Version}' sciefig)" = amd64:1.2.6
test -x /usr/bin/sciefig
desktop-file-validate /usr/share/applications/com.sciefig.desktop.desktop
test -s /opt/sciefig/_internal/resources/models/scratch_gap_forest_v1.npz
test -s /opt/sciefig/_internal/resources/models/scratch_gap_verifier_v1.npz
qt_dir=/opt/sciefig/_internal/PyQt6/Qt6
qt_dependencies=$(LD_LIBRARY_PATH="$qt_dir/lib:/opt/sciefig/_internal" ldd "$qt_dir/plugins/platforms/libqxcb.so" "$qt_dir/plugins/imageformats/libqtiff.so")
if grep -q 'not found' <<< "$qt_dependencies"; then
  printf '%s\n' "$qt_dependencies"
  exit 1
fi
tesseract --list-langs | grep -qx eng
useradd -m sciefig-test
work=$(mktemp -d)
chown sciefig-test "$work"
for flow in blank wb; do
  args=()
  if [ "$flow" = wb ]; then args+=(--wb-demo); fi
  runuser -u sciefig-test -- env QT_QPA_PLATFORM=xcb QT_OPENGL=software SCIEFIG_RELEASE_SMOKE=1 \
    SCIEFIG_RELEASE_SMOKE_MARKER="$work/$flow.ok" SCIEFIG_RELEASE_SMOKE_LOG="$work/$flow.fault" \
    LOCALAPPDATA="$work" timeout 90 xvfb-run -a /usr/bin/sciefig "${args[@]}"
  test "$(cat "$work/$flow.ok")" = main-window-closed
  test ! -s "$work/$flow.fault"
done
python3 - "$work" <<'PY'
import sys
import numpy as np
from pathlib import Path
root = Path(sys.argv[1])
y, x = np.mgrid[:128, :128]
image = sum(np.exp(-((y-cy)**2+(x-cx)**2)/80) for cy, cx in ((32,32),(32,96),(96,32),(96,96)))
np.save(root/'input.npy', image.astype(np.float32))
PY
for model in cyto3 nuclei cyto3_dapi_reviewed_v1 cyto3_he_fiber_boundary_v1 cyto3_laminin_final_v1 truefad_myotube; do
  runuser -u sciefig-test -- timeout 120 /opt/sciefig/cellpose/ScieFig_Cellpose \
    "$work/input.npy" "$work/$model.npy" --model "$model" --device cpu --min-size 10
done
python3 - "$work" <<'PY'
import json, sys
from pathlib import Path
import numpy as np
root = Path(sys.argv[1])
for model in ('cyto3', 'nuclei', 'cyto3_dapi_reviewed_v1', 'cyto3_he_fiber_boundary_v1',
              'cyto3_laminin_final_v1', 'truefad_myotube'):
    data = np.load(root/f'{model}.npy')
    info = json.loads((root/f'{model}.json').read_text())
    assert data.shape == (128, 128) and np.isfinite(data).all() and data.max() > 0, model
    assert info['device'] == 'cpu' and info['model'] == model, info
print('Installed ScieFig, X11 startup, WB and six offline CPU models passed.')
PY
