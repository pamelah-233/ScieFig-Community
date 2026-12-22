from PyQt6.QtWidgets import QMessageBox
from ui.labels import label as L


def other_assay_uids(analysis, task):
    """Existing measurements only. A zero-valued observation is still a measurement."""
    seen = set()
    if task != "scratch":
        seen.update(uid for uid, row in analysis.get("scratch_measurements", {}).items()
                    if row.get("status") == "measured")
    if task != "transwell":
        seen.update(uid for uid, row in analysis.get("transwell_measurements", {}).items()
                    if row.get("cell_count") is not None)
    if task != "ihc":
        seen.update(row["image_uid"] for row in analysis.get("ihc_measurements", [])
                    if row.get("image_uid"))
    return seen


def confirm_assay_sources(parent, panel, task, sources):
    """Return only the inputs for this run. Never remove saved analysis results."""
    foreign = other_assay_uids(panel.analysis, task).intersection(sources)
    if not foreign:
        return sources
    total, different = len(sources), len(foreign)
    remain = total - different
    name = L("划痕", "Scratch") if task == "scratch" else "Transwell"
    box = QMessageBox(parent)
    box.setObjectName("AssayMeasurementScope")
    box.setWindowTitle(L("确认分析范围", "Confirm analysis scope"))
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(L(f"{name} 将分析 {total} 张图，其中 {different} 张已有其他检测结果。",
                  f"{name} will analyze {total} images. {different} already have results from another assay."))
    box.setInformativeText(L("排除只对本次运行有效，不会删除任何已有结果。",
                             "Excluding images skips them for this run. Existing results are kept."))
    exclude = box.addButton(L(f"排除这 {different} 张，只分析 {remain} 张", f"Exclude {different}; analyze {remain}"),
                            QMessageBox.ButtonRole.AcceptRole)
    exclude.setObjectName("assayScopeExclude")
    exclude.setEnabled(remain > 0)
    all_images = box.addButton(L(f"仍分析全部 {total} 张", f"Analyze all {total}"),
                               QMessageBox.ButtonRole.ActionRole)
    all_images.setObjectName("assayScopeAll")
    cancel = box.addButton(L("取消", "Cancel"), QMessageBox.ButtonRole.RejectRole)
    cancel.setObjectName("assayScopeCancel")
    box.setDefaultButton(exclude if remain else cancel)
    box.setEscapeButton(cancel)
    box.exec()
    if box.clickedButton() is all_images:
        return sources
    if remain and box.clickedButton() is exclude:
        return {uid: value for uid, value in sources.items() if uid not in foreign}
    return {}
