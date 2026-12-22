# 1.3.0 PyQt6 compatibility and Figure editing
"""Project opening and file routing at startup."""
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMessageBox

from core.models import Project
from core.utils.image_formats import WHOLE_SLIDE_SUFFIXES, mirax_has_slide_data
from core.utils.i18n import tr, trf


def open_project_path(window, path: str | Path, *, confirm_unsaved: bool = True) -> bool:
    if confirm_unsaved and not window._confirm_destructive_action(tr('action_open_project')):
        return False
    previous_project = window.project
    previous_baseline = window._clean_project_fingerprint
    loaded_project = None
    try:
        loaded_project = Project.load_sfig(path)
        window.project = loaded_project
        window._load_browser_workspace_state()
        if hasattr(window, 'analysis_state'):
            window.analysis_state.restore_session()
        else:
            window.set_module(window.active_module)
        window._capture_clean_project_baseline()
        if hasattr(window, 'project_recovery'):
            window.project_recovery.note_leaving_project(previous_project.project_uuid)
    except Exception as exc:
        from core.models.composer import UnsupportedComposite
        from ui.labels import label
        if isinstance(exc, UnsupportedComposite):
            QMessageBox.warning(window, tr('open_failed_title'), label(
                '工程包含当前版本不支持的组合子图。请使用对应开发版打开。原文件未修改。',
                'This project contains unsupported composite panels. Open it in the corresponding development version. The file is unchanged.'))
            return False
        window.project = previous_project
        window._clean_project_fingerprint = previous_baseline
        if loaded_project is not None and loaded_project is not previous_project:
            window._dispose_project_transient_caches(loaded_project)
        try:
            window.set_module(window.active_module)
        except Exception:
            pass
        QMessageBox.warning(window, tr('open_failed_title'), tr('open_failed_message'))
        return False
    window._dispose_project_transient_caches(previous_project)
    window._project_path = Path(path).resolve()
    affected = [str(p.panel_id) for p in loaded_project.panels if p.data.get('wb_statistics_review')]
    if affected:
        from ui.labels import label
        QMessageBox.warning(window, tr('wb_statistics_title'), label(
            '以下 WB 结果无法确认目标蛋白，已暂停使用。原始条带、定量数据和旧统计记录均已保留。请选择目标蛋白重新统计。\n',
            'The target protein is ambiguous. Original strips, measurements and previous statistics are retained. Select a target and recalculate.\n') + ', '.join(affected))
    window.statusBar().showMessage(trf('loaded_project_status', name=Path(path).name), 4000)
    return True


def _open_startup_image(window, path: Path) -> None:
    path = path.absolute()
    if not path.is_file():
        QMessageBox.warning(window, tr('viewer_load_failed'), str(path))
        return
    if path.suffix.lower() == '.mrxs' and not mirax_has_slide_data(path):
        QMessageBox.warning(window, tr('viewer_load_failed'), tr('viewer_slide_missing_mirax'))
        return
    window.set_module('viewer')
    window.image_browser_workspace.open_folder(path.parent, initial_image=path)
    window._capture_clean_project_baseline()


def schedule_startup_project(window, arguments: list[str], *, on_finished=None) -> None:
    image_suffixes = {'.czi'} | WHOLE_SLIDE_SUFFIXES
    path = next((Path(value) for value in arguments if Path(value).suffix.lower() in image_suffixes | {'.sfig'}), None)
    if path is None:
        if on_finished is None:
            window.project_recovery.schedule_startup_recovery()
        else:
            window.project_recovery.schedule_startup_recovery(on_finished=on_finished)
        return

    def open_requested_file():
        if path.suffix.lower() in image_suffixes:
            _open_startup_image(window, path)
        else:
            # A fresh startup has no user edits. Do not replace the requested file with a recovery prompt.
            open_project_path(window, path, confirm_unsaved=False)
        if on_finished is not None:
            on_finished()

    QTimer.singleShot(0, open_requested_file)

