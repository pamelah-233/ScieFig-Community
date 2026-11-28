from __future__ import annotations

import csv
from math import hypot
from pathlib import Path

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from core.utils.i18n import tr, trf
from core.utils.logging import log_exception
from core.utils.recent_directory import remember_file_directory
from ui.export_menu import suggested_export_path
from ui.widgets.scratch_controls import paint_scratch_boundaries


class ScratchAssayController:
    def __init__(self, window) -> None:
        self.window = window
        self.controls = window.data_panel.ihc_scratch
        self.controls.run_button.clicked.connect(self.run)
        self.controls.export_button.clicked.connect(self.export)
        self.controls.export_image_button.clicked.connect(lambda: self.export_image(marked_only=True))
        self.controls.reset_boundaries_button.clicked.connect(self._reset_boundaries)
        self.controls.image_selected.connect(window.select_ihc_image)
        workspace = window.ihc_workspace
        workspace.measurement_calibration_changed.connect(self._calibration_changed)
        workspace.canvas.preview_mode_changed.connect(self._sync_editor)
        workspace.canvas.scratch_boundaries_changed.connect(self._commit_boundaries)

    def _calibration_changed(self) -> None:
        if self.window.active_module == "ihc" and self.controls.isVisible():
            self.refresh(self.window._active_ihc_panel())

    def refresh(self, panel) -> None:
        image = panel.active_image() or {}
        self.controls.refresh(panel.images(), self._results(panel), str(image.get("uid", "")),
                              self.window._analysis_job_service.is_busy("scratch"))
        self._sync_editor()

    def _active_result(self):
        window = self.window
        if window.active_module != "ihc":
            return None, None, None
        panel = window._active_ihc_panel()
        if panel.data.get("ihc_measurement_task") != "scratch":
            return None, None, None
        image = panel.active_image() or {}
        uid = image.get("uid")
        return panel, uid, panel.analysis.get("scratch_measurements", {}).get(uid)

    def _sync_editor(self, *_args):
        workspace = self.window.ihc_workspace
        canvas = workspace.canvas
        if canvas.image_label is None:
            return
        _panel, uid, result = self._active_result()
        show = (result is not None and result["status"] == "measured" and workspace.current_step == 1
                and canvas.current_preview_mode() == "overlay" and canvas._preview_image_uid == f"scratch:{uid}")
        canvas.image_label.set_scratch_result(
            result if show else None, show and not self.window._analysis_job_service.is_busy("scratch")
        )

    def _commit_boundaries(self, boundaries):
        from core.image_analysis.scratch_assay import measure_adjusted_scratch

        panel, uid, result = self._active_result()
        if result is None or self.window._analysis_job_service.is_busy("scratch"):
            return
        adjusted = measure_adjusted_scratch(result, boundaries)
        if adjusted is result:
            return
        panel.analysis["scratch_measurements"][uid] = adjusted
        panel.append_audit("adjust_scratch_boundaries", uid)
        self.window.project.touch()
        self.refresh(panel)

    def _reset_boundaries(self):
        panel, uid, result = self._active_result()
        if result is None or "automatic_result" not in result or self.window._analysis_job_service.is_busy("scratch"):
            return
        panel.analysis["scratch_measurements"][uid] = result["automatic_result"]
        panel.append_audit("reset_scratch_boundaries", uid)
        self.window.project.touch()
        self.refresh(panel)

    def run(self) -> None:
        from core.image_analysis.scratch_assay import measure_scratch_image

        window = self.window
        if window.active_module != "ihc":
            return
        service = window._analysis_job_service
        if any(service.is_busy(key) for key in ("ihc", "import:ihc", "transwell", "scratch")):
            window.statusBar().showMessage(tr("transwell_busy"), 4000)
            return
        panel = window._active_ihc_panel()
        project = window.project
        images = panel.images() if self.controls.scope.currentData() == "all" else [panel.active_image()]
        previous = panel.analysis.get("scratch_measurements", {})
        sources = {str(image["uid"]): str(image["source_path"]) for image in images if image
                   and "automatic_result" not in previous.get(str(image["uid"]), {})}
        if not sources:
            if any(images):
                window.statusBar().showMessage(tr("scratch_manual_preserved"), 4000)
            return

        def work() -> dict:
            return {uid: measure_scratch_image(path) for uid, path in sources.items()}

        def is_current() -> bool:
            if window.project is not project or panel not in project.panels:
                return False
            current = {str(image["uid"]): str(image["source_path"]) for image in panel.images()}
            return all(current.get(uid) == path for uid, path in sources.items())

        def apply(results: dict) -> None:
            panel.analysis.setdefault("scratch_measurements", {}).update(results)
            panel.append_audit("measure_scratch", str(len(results)))
            if window.active_module == "ihc" and panel is window._active_ihc_panel():
                window._refresh_ihc_preview(panel)
                measured = sum(result["status"] == "measured" for result in results.values())
                window.statusBar().showMessage(trf("scratch_complete", measured=measured, total=len(results)), 4500)

        def fail(error: Exception) -> None:
            log_path = log_exception("Scratch assay measurement failed", error)
            QMessageBox.warning(window, tr("ihc_task_scratch"),
                                trf("error_with_traceback", error=error, path=log_path))

        service.start(key="scratch", work=work, on_success=apply, on_error=fail, is_current=is_current)

    @staticmethod
    def _results(panel) -> dict:
        stored = panel.analysis.get("scratch_measurements", {})
        output = {}
        for image in panel.images():
            uid = str(image["uid"])
            if uid not in stored:
                continue
            result = dict(stored[uid], mean_width_um=None, wound_area_um2=None)
            if result["status"] == "measured":
                scale = panel.measurement_scale_bar(uid)
                if scale["calibrated"] and not scale["assumed"]:
                    x_scale, y_scale = float(scale["um_per_px_x"]), float(scale["um_per_px_y"])
                    width_scale, along_scale = ((x_scale, y_scale) if result["orientation"] == "vertical"
                                                else (y_scale, x_scale))
                    slope = result["width_slope"]
                    correction = width_scale * hypot(1, slope) / hypot(1, slope * width_scale / along_scale)
                    result["mean_width_um"] = result["mean_width_px"] * correction
                    result["wound_area_um2"] = result["wound_area_px"] * x_scale * y_scale
            output[uid] = result
        return output

    def export(self) -> None:
        window = self.window
        panel = window._active_ihc_panel()
        results = self._results(panel)
        if not results:
            QMessageBox.information(window, tr("ihc_task_scratch"), tr("scratch_no_result"))
            return
        path, _ = QFileDialog.getSaveFileName(window, tr("export_results_csv"),
                                             suggested_export_path("scratch_measurements.csv"), "CSV (*.csv)")
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")
        columns = ("status", "orientation", "method", "area_definition", "mean_width_px", "width_sd_px", "wound_area_px",
                   "field_area_px", "wound_area_pct", "mean_width_um", "wound_area_um2")
        try:
            with target.open("w", encoding="utf-8-sig", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(("image", "group", *columns))
                for image in panel.images():
                    result = results.get(str(image["uid"]))
                    if result is not None:
                        values = [f"{value:.6f}" if isinstance(value, float) else value
                                  for value in (result.get(key) for key in columns)]
                        writer.writerow((image.get("source_name", ""), image.get("group", ""), *values))
        except OSError as error:
            window._report_export_failure(tr("export_results_csv"), error)
            return
        remember_file_directory(target)

    def export_image(self, *, marked_only: bool = False) -> None:
        from ui.panels.ihc_workspace import apply_ihc_native_export_scale

        window = self.window
        panel = window._active_ihc_panel()
        active = panel.active_image()
        result = panel.analysis.get("scratch_measurements", {}).get(str((active or {}).get("uid", "")))
        has_overlay = result is not None and result["status"] == "measured"
        if marked_only:
            if not has_overlay:
                return
            source = "overlay"
        else:
            source = window._choose_export_image_source(
                has_original=active is not None, has_overlay=has_overlay,
                default_overlay=window.ihc_workspace.current_preview_mode() == "overlay",
            )
        if source is None or active is None:
            return
        source_name = Path(str(active.get("source_name") or "scratch")).stem
        path, selected_filter = QFileDialog.getSaveFileName(
            window, tr("scratch_export_boundaries" if marked_only else "export_image_title"),
            suggested_export_path(f"{source_name}_boundaries.png"),
            window._build_ihc_overlay_export_dialog_filter(),
        )
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".tif" if "TIFF" in selected_filter.upper() else ".png")
        try:
            uid = str(active["uid"])
            image = panel.display_qimage(uid) if source == "adjusted" else panel.source_qimage(uid)
            if source == "overlay":
                image = self._marked_image(image, result)
            image = apply_ihc_native_export_scale(image, panel, uid,
                                                 committed_scale=panel.measurement_scale_bar(uid))
            target, image_format = window._normalize_ihc_overlay_export_target(target)
            if not image.save(str(target), image_format):
                raise OSError(f"Could not export scratch image: {target}")
        except (ValueError, OSError) as error:
            window._report_export_failure(tr("export_image_title"), error)
            return
        remember_file_directory(target)
        window.statusBar().showMessage(trf("exported_file_status", name=target.name), 4000)

    def show_preview(self, panel, active_image: dict, preview: QImage | None) -> None:
        workspace = self.window.ihc_workspace
        canvas = workspace.canvas
        uid = str(active_image["uid"])
        identity = f"scratch:{uid}"
        showing_original = (canvas._preview_image_uid == identity and canvas.has_overlay_pixmap()
                            and canvas.current_preview_mode() == "original")
        canvas.bind_preview_image(identity)
        canvas.clear_roi_rect()
        workspace.set_example_markers([])
        workspace.set_roi_selection_enabled(False)
        workspace.set_point_selection_enabled(False)
        if preview is None:
            preview = panel.source_qimage(uid)
        name = str(active_image.get("source_name", ""))
        pixmap = QPixmap.fromImage(preview)
        canvas.set_pixmap(pixmap, title=tr("ihc_task_scratch"), body=name, is_overlay=False)
        result = panel.analysis.get("scratch_measurements", {}).get(uid)
        if result is None or result["status"] != "measured":
            return
        canvas.set_pixmap(pixmap, title=tr("scratch_overlay"), body=name, is_overlay=True)
        if showing_original:
            canvas.show_original_preview()

    @staticmethod
    def _marked_image(preview: QImage, result: dict) -> QImage:
        marked = preview.convertToFormat(QImage.Format.Format_RGB32)
        painter = QPainter(marked)
        paint_scratch_boundaries(painter, QRectF(marked.rect()), result, result["boundaries"])
        painter.end()
        return marked
