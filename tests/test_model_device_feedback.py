import json
import sys
from types import SimpleNamespace
import time

import pytest
from PyQt6 import QtCore
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QWidget


from core.image_analysis.cellpose_backend import cellpose_gpu_device


GPU_DEVICE = cellpose_gpu_device()


@pytest.mark.skipif(GPU_DEVICE is None, reason='GPU selection requires a GPU option')
@pytest.mark.parametrize('reported', [GPU_DEVICE, 'cpu', 'unavailable'])
def test_toolbar_only_reports_connected_after_worker_confirmation(
        tmp_path, monkeypatch, qt_application, reported):
    from core.image_analysis import cellpose_backend as backend
    from ui.widgets.app_shell import V9AppShell
    from core.utils.i18n import tr
    settings_class = QtCore.QSettings
    monkeypatch.setattr(QtCore, 'QSettings', lambda *args: settings_class(
        str(tmp_path/'device.ini'), settings_class.Format.IniFormat))
    script = tmp_path/'probe.py'
    script.write_text('import sys,json,time\nfrom pathlib import Path\n'
        'time.sleep(.1)\n'
        + ("sys.stderr.write('CUDA unavailable');sys.exit(1)\n" if reported == 'unavailable' else
           f"Path(sys.argv[1]).with_suffix('.json').write_text(json.dumps({{'device': {reported!r}}}))\n"))
    def probe(folder, device):
        target = folder/'labels.npy'
        return [sys.executable, str(script), str(target)], target
    monkeypatch.setattr(backend, 'device_probe_command', probe, raising=False)
    backend.set_cellpose_device_preference('cpu')
    shell = V9AppShell(QWidget(), QWidget(), QWidget(), {}, ['Nature'])
    try:
        assert hasattr(shell, 'model_device_controller')
        combo = shell.cellpose_device_combo
        combo.setCurrentIndex(combo.findData(GPU_DEVICE))
        assert tr('model_device_checking') in combo.currentText()
        deadline = time.monotonic()+5
        while shell.model_device_controller.state == 'checking' and time.monotonic() < deadline:
            qt_application.processEvents()
            QTest.qWait(10)
        expected = 'ready' if reported == GPU_DEVICE else 'unavailable'
        assert shell.model_device_controller.state == expected
        assert tr('model_device_gpu_ready' if expected == 'ready' else 'model_device_unavailable') in combo.currentText()
        assert combo.currentData() == backend.cellpose_device_preference() == GPU_DEVICE
        if reported == 'unavailable':
            assert 'CUDA unavailable' in combo.toolTip()
        combo.setCurrentIndex(combo.findData('cpu'))
        assert tr('model_device_checking') in combo.currentText()
        shell.model_device_controller.retranslate()
        assert tr('model_device_checking') in combo.currentText()
    finally:
        shell.close()
        shell.deleteLater()
        qt_application.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)



def test_intel_macos_ignores_old_mps_preference_and_confirms_cpu(
        tmp_path, monkeypatch, qt_application):
    from core.image_analysis import cellpose_backend as backend
    from ui.widgets.app_shell import V9AppShell

    monkeypatch.setattr(backend, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(backend, 'machine', lambda: 'x86_64')
    settings = QtCore.QSettings(str(tmp_path/'device.ini'), QtCore.QSettings.Format.IniFormat)
    settings.setValue('cellpose/device', 'mps')
    monkeypatch.setattr(QtCore, 'QSettings', lambda *args: settings)
    assert backend.cellpose_device_preference() == 'cpu'
    with pytest.raises(ValueError):
        backend.set_cellpose_device_preference('mps')

    script = tmp_path/'probe.py'
    script.write_text('import sys\nfrom pathlib import Path\n'
                      'Path(sys.argv[1]).with_suffix(".json").write_text('
                      + repr(json.dumps({"device": "cpu"})) + ')\n',
                      encoding='utf-8')
    def probe(folder, device):
        assert device == 'cpu'
        target = folder/'labels.npy'
        return [sys.executable, str(script), str(target)], target

    monkeypatch.setattr(backend, 'device_probe_command', probe)
    shell = V9AppShell(QWidget(), QWidget(), QWidget(), {}, ['Nature'])
    try:
        combo = shell.cellpose_device_combo
        assert combo.count() == 1 and combo.currentData() == 'cpu'
        controller = shell.model_device_controller
        controller.check_current_device()
        deadline = time.monotonic()+5
        while controller.state == 'checking' and time.monotonic() < deadline:
            qt_application.processEvents()
            QTest.qWait(10)
        assert controller.state == 'ready'
    finally:
        shell.close()
        shell.deleteLater()
        qt_application.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
