"""A completed job must not deliver into a Qt wrapper disposed at window shutdown."""
import pytest
from PyQt6.QtCore import QCoreApplication
from PyQt6.sip import delete as late_delete
from ui.controllers.analysis_job_service import _AnalysisWorker


@pytest.mark.parametrize("raises", [False, True])
def test_job_finished_after_signal_object_released(raises):
    app = QCoreApplication.instance() or QCoreApplication([])
    class Result:
        released = False
        def dispose(self):
            self.released = True
    result = Result()
    def work():
        if raises:
            raise ValueError("normal analysis failure")
        return result
    worker = _AnalysisWorker("probe", work)
    late_delete(worker.signals)
    worker.run()
    assert result.released is (not raises)


def test_live_signal_still_reports_analysis_failure():
    app = QCoreApplication.instance() or QCoreApplication([])
    def fail():
        raise ValueError("expected analysis failure")
    worker = _AnalysisWorker("probe", fail)
    observed = []
    worker.signals.failed.connect(lambda key, err: observed.append((key, str(err))))
    worker.run()
    assert observed == [("probe", "expected analysis failure")]
