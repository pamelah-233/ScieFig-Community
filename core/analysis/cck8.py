from __future__ import annotations

from collections import defaultdict
from itertools import cycle
from math import isfinite, nan, sqrt
from pathlib import Path
import re
from statistics import mean, stdev
import unicodedata


GROUP = {"group", "groupname", "condition", "treatment", "分组", "组别", "组名", "实验组", "处理组", "处理"}
TIME = {"time", "timepoint", "时间", "时间点"}
AXIS = TIME | {"dose", "concentration", "浓度", "药物浓度", "剂量", "x"}
REPEAT = {"replicate", "rep", "重复", "平行", "重复编号", "孔位", "well", "sample", "样本"}
CONTROL = {"control", "ctrl", "vehicle", "untreated", "对照", "对照组", "溶剂对照", "未处理", "未处理组"}
BLANK = {"blank", "blankcontrol", "空白", "空白组", "空白孔", "空白对照", "空白对照组"}
SUMMARY = {"mean", "average", "sd", "sem", "n", "均值", "平均", "平均值", "标准差", "标准误"}
NOTES = {"note", "notes", "comment", "comments", "备注", "说明"}
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUMBER_ONLY = re.compile(NUMBER)
VALUE = re.compile(rf"({NUMBER})\s*([^\d+.-].*)?")
OD = re.compile(r"(?:od|abs|absorbance|吸光度)(?:值|450(?:nm)?|\(450(?:nm)?\)|\[450(?:nm)?\])?|a450")
WAVELENGTH = re.compile(r"(?:od|abs|absorbance|吸光度|a)[(\[]?\d{3}(?:nm)?[)\]]?")
WELL = re.compile(r"[A-Z]{1,2}0?[1-9]\d?", re.I)
REPLICATE_SUFFIX = re.compile(r"[\s._/(-]*(?:rep(?:licate)?|重复|平行)[\s._#-]*\d+\s*\)?$", re.I)


class CCK8ImportError(ValueError):
    def __init__(self, reason: str, **context: object):
        super().__init__(reason)
        self.reason = reason
        self.context = context


def _label(value) -> str:
    return str(value).strip() if value is not None else ""


def _key(value) -> str:
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", _label(value))).casefold()


def _axis_key(value) -> str:
    return _key(re.split(r"[（(/\[／]", _label(value), maxsplit=1)[0])


def _od_header(value) -> bool:
    return bool(OD.fullmatch(_key(value)))


def _repeat_column(value) -> bool:
    return bool(re.fullmatch(r"(?:rep(?:licate)?|重复|平行)\d+|(?:od|吸光度)\d{1,2}", _key(value))) or (
        REPLICATE_SUFFIX.search(_label(value)) is not None and _od_header(REPLICATE_SUFFIX.sub("", _label(value)))
    )


def _number(value) -> float | None:
    if _key(value) in {"", "na", "n/a", "#n/a"}:
        return None
    if isinstance(value, bool):
        raise ValueError("boolean")
    number = float(value)
    if not isfinite(number):
        raise ValueError("non-finite value")
    return number


def _axis_value(value) -> tuple[float, str] | None:
    match = VALUE.fullmatch(unicodedata.normalize("NFKC", _label(value)))
    if not match:
        return None
    return float(match[1]), (match[2] or "").strip()


def _sheet_rows(rows: list, sheet_name: str, merged_labels: dict, percent_cells: set) -> dict | None:
    if not rows:
        return None
    preview = rows[:60]
    first_row = next((row for row in preview if any(_label(cell) for cell in row)), ())
    first_label = _key(next((cell for cell in first_row if _label(cell)), ""))
    if first_label in {"runlog", "layoutdefinitions"}:
        return None
    raw_plate = first_label == "measurementresults" or any(
        {"wellpositions", "rawdata"}.issubset(keys) or
        ("wellpositions" in keys and any(re.fullmatch(r"label\d+", key) for key in keys))
        for keys in (set(map(_key, row)) for row in preview[:20])
    )
    if raw_plate:
        raise CCK8ImportError("plate", sheet=sheet_name)

    # Some grouped plate exports put OD and calculated inhibition in separate
    # blocks on the same sheet. Only start from an explicit OD section title.
    if first_label in {"od", "odvalue", "od450", "吸光度", "吸光度值"}:
        first_index = rows.index(first_row)
        for index, row in enumerate(rows[first_index + 1:], first_index + 1):
            cells = [_key(cell) for cell in row if _label(cell)]
            if len(cells) == 1 and re.search(r"inhibit.*ratio|viability|抑制率|存活率", cells[0]):
                rows = rows[:index]
                break
        workbook_header = first_index + 1
        if workbook_header + 1 < len(rows):
            names = rows[workbook_header]
            first_repeat = _key(rows[workbook_header + 1][0])
            if _key(names[0]) in GROUP and re.fullmatch(r"(?:rep|replicate|repeat|重复)\d+#?", first_repeat):
                # The raw OD section ends at the first unnamed column. Some
                # exports put calculated means beside it, after a blank gutter.
                width = next((i for i, name in enumerate(names[1:], 1) if not _label(name)), len(names))
                rows = [row[:width] for row in rows]
                rows[workbook_header] = ("Replicate", *names[1:width])
        preview = rows[:60]

    # An unnamed group table can only start at its actual header. Do not scan
    # measurement rows for plausible group names such as temperatures or wells.
    wide_header = next((i for i, row in enumerate(preview) if sum(bool(_label(cell)) for cell in row) >= 2), None)
    explicit_headers = [i for i, row in enumerate(preview) if any(_key(cell) in GROUP for cell in row)]
    candidates = dict.fromkeys([*explicit_headers, *([wide_header] if wide_header is not None else [])])
    for header_index in candidates:
        headers = preview[header_index]
        keys = [_key(value) for value in headers]
        axes = [i for i, value in enumerate(headers) if _axis_key(value) in AXIS]
        groups = [i for i, key in enumerate(keys) if key in GROUP]
        x_column = next((i for i in axes if _axis_key(headers[i]) in TIME), axes[0] if axes else None)
        x_label = _label(headers[x_column]) if x_column is not None else ""
        group_column = groups[0] if groups else None
        series = []
        if group_column is not None:
            od_columns = [i for i, value in enumerate(headers) if _od_header(value) or _repeat_column(value)]
            if any(WAVELENGTH.fullmatch(key) and not _od_header(key) for key in keys) and not any(
                "450" in keys[i] for i in od_columns
            ):
                raise CCK8ImportError("wavelength", sheet=sheet_name)
            if od_columns:
                if any("450" in keys[i] for i in od_columns) and any("450" not in keys[i] for i in od_columns):
                    raise CCK8ImportError("channels", sheet=sheet_name)
                series = [(i, None, None) for i in od_columns]
            elif x_column is None:
                series = [(i, None, _label(value)) for i, value in enumerate(headers)
                          if i != group_column and _axis_value(value) is not None]
        if not series:
            if header_index != wide_header:
                continue
            group_column = None
            excluded = set(axes) | {i for i, key in enumerate(keys) if key in REPEAT | SUMMARY | NOTES}
            if any(_od_header(value) or _repeat_column(value) or WAVELENGTH.fullmatch(_key(value))
                   or WELL.fullmatch(_label(value)) for i, value in enumerate(headers) if i not in excluded):
                continue
            series = [(i, REPLICATE_SUFFIX.sub("", _label(value)).strip(), None)
                      for i, value in enumerate(headers) if i not in excluded and isinstance(value, str)
                      and value.strip() and not NUMBER_ONLY.fullmatch(value.strip())]
            if groups and not any(_key(group) not in GROUP for _, group, _ in series):
                continue
            if x_column is None and len({group for _, group, _ in series}) < 2:
                continue
        if not series:
            continue

        records = []
        secondary = [i for i in axes if i != x_column]
        if group_column is None and any(re.search(r"viability\s*[(（]?\s*[%％]|normalized\s+od|存活率|活力百分比|归一化", _label(value), re.I)
                                        for row in rows[:header_index + 1] for value in row if _label(value)):
            raise CCK8ImportError("percent", sheet=sheet_name)
        unlabelled = [i for i, header in enumerate(headers) if not _label(header)] if group_column is None else []
        for row_index, row in enumerate(rows[header_index + 1:], header_index + 2):
            if not any(_label(cell) for cell in row):
                continue
            def label_at(column: int) -> str:
                return _label(row[column]) or merged_labels.get((row_index, column), "")

            row_group = label_at(group_column) if group_column is not None else ""
            if _key(row_group) in SUMMARY or (group_column is None and _key(row[0]) in SUMMARY):
                continue
            if group_column is None and (any(_axis_key(cell) in AXIS for cell in row if _label(cell)) or any(
                NUMBER_ONLY.fullmatch(label_at(i)) for i in unlabelled
            )):
                raise CCK8ImportError("ambiguous", sheet=sheet_name, row=row_index)
            for value_column, wide_group, wide_x in series:
                if (row_index, value_column) in percent_cells:
                    raise CCK8ImportError("percent", sheet=sheet_name)
                try:
                    od = _number(row[value_column])
                except (TypeError, ValueError, OverflowError):
                    if group_column is None and x_column is None:
                        # A title or notes sheet is not an OD table merely because it has text headings.
                        records = []
                        break
                    raise CCK8ImportError("od", sheet=sheet_name, row=row_index) from None
                if od is None:
                    continue
                group = wide_group or row_group
                x = label_at(x_column) if x_column is not None else wide_x
                if not group or (x_column is not None and not x and _key(group) not in BLANK):
                    raise CCK8ImportError("label", sheet=sheet_name, row=row_index)
                if secondary and _key(group) not in BLANK:
                    if not all(label_at(i) for i in secondary):
                        raise CCK8ImportError("label", sheet=sheet_name, row=row_index)
                    group += " · " + ", ".join(f"{_label(headers[i])} {label_at(i)}" for i in secondary)
                records.append([group, x or None, od])
            else:
                continue
            break
        if not any(_key(group) not in BLANK for group, _, _ in records):
            continue
        axis = _ordered_axis(records, sheet_name)
        return {"name": sheet_name, "records": records, "axis": axis, "x_label": x_label}
    return None


def _ordered_axis(records: list, sheet: str) -> list:
    labels = list(dict.fromkeys(x for group, x, _ in records if x is not None and _key(group) not in BLANK))
    if not labels:
        return []
    parsed = [_axis_value(x) for x in labels]
    if not all(parsed):
        return [[x, float(i)] for i, x in enumerate(labels)]
    units = {unit for _, unit in parsed if unit}
    if len(units) > 1 or not all(isfinite(value) for value, _ in parsed):
        raise CCK8ImportError("units", sheet=sheet)
    unit = next(iter(units), "")
    positions = {value: f"{str(value).removesuffix('.0')} {unit}".strip() for value, _ in parsed}
    for record in records:
        value = _axis_value(record[1])
        if value and (not value[1] or value[1] in units):
            record[1] = positions.get(value[0], record[1])
    return [[positions[value], value] for value in sorted(positions)]


def _excel_tables(path: Path):
    if path.suffix.lower() == ".xls":
        import xlrd

        book = xlrd.open_workbook(str(path), formatting_info=True)
        try:
            for sheet in book.sheets():
                rows = [tuple(sheet.row_values(index)) for index in range(sheet.nrows)]
                merged = {(row + 1, start_column): _label(rows[start][start_column])
                          for start, end, start_column, end_column in sheet.merged_cells if end_column == start_column + 1
                          for row in range(start + 1, end)}
                percentages = {
                    (row + 1, column) for row in range(sheet.nrows) for column in range(sheet.ncols)
                    if sheet.cell_type(row, column) == xlrd.XL_CELL_NUMBER
                    and "%" in book.format_map[book.xf_list[sheet.cell_xf_index(row, column)].format_key].format_str
                }
                yield sheet.name, rows, merged, percentages
        finally:
            book.release_resources()
        return

    from openpyxl import load_workbook
    book = load_workbook(path, data_only=True)
    try:
        for sheet in book.worksheets:
            merged_labels = {
                (row, region.min_col - 1): _label(sheet.cell(region.min_row, region.min_col).value)
                for region in sheet.merged_cells.ranges if region.min_col == region.max_col
                for row in range(region.min_row + 1, region.max_row + 1)
            }
            rows, percent_cells = [], set()
            for row_index, row in enumerate(sheet.iter_rows(), 1):
                rows.append(tuple(cell.value for cell in row))
                percent_cells.update((row_index, i) for i, cell in enumerate(row)
                                     if isinstance(cell.value, (int, float)) and "%" in cell.number_format)
            yield sheet.title, rows, merged_labels, percent_cells
    finally:
        book.close()


def load_cck8_workbook(path: str | Path) -> list[dict]:
    path = Path(path)
    if path.suffix.lower() not in {".xlsx", ".xlsm", ".xls"}:
        raise CCK8ImportError("format")
    found, invalid = [], []
    for name, rows, merged_labels, percent_cells in _excel_tables(path):
        try:
            result = _sheet_rows(rows, name, merged_labels, percent_cells)
        except CCK8ImportError as error:
            invalid.append(error)
            continue
        if result is not None:
            found.append(result)
    if found:
        if invalid:
            found[0]["skipped_sheets"] = [error.context.get("sheet") for error in invalid]
        return found
    raise invalid[0] if invalid else CCK8ImportError("layout")


def cck8_groups(sheet: dict) -> list[str]:
    return list(dict.fromkeys(group for group, _, _ in sheet["records"] if _key(group) not in BLANK))


def cck8_control(groups: list[str]) -> str:
    matches = [group for group in groups if _key(group) in CONTROL]
    return matches[0] if len(matches) == 1 else ""


def summarize_cck8(sheet: dict, mode: str = "raw", control: str = "") -> list[dict]:
    samples, blanks = defaultdict(list), defaultdict(list)
    for group, x, value in sheet["records"]:
        if _key(group) in BLANK:
            blanks[x].append(value)
        else:
            samples[group, x].append(value)
    if mode == "relative" and control not in cck8_groups(sheet):
        raise CCK8ImportError("control")
    result = []
    order = {x: i for i, (x, _) in enumerate(sheet["axis"])}
    subtract_blank = mode == "corrected" or (mode == "relative" and bool(blanks))
    for group in cck8_groups(sheet):
        for _, x in sorted((key for key in samples if key[0] == group), key=lambda key: order.get(key[1], 0)):
            blank = 0.0
            if subtract_blank:
                values = blanks.get(x) or (blanks.get(None) if set(blanks) == {None} else None)
                if not values:
                    raise CCK8ImportError("blank", point=x or group)
                blank = mean(values)
            denominator = 1.0
            if mode == "relative":
                control_values = samples.get((control, x))
                corrected = mean(control_values) - blank if control_values else 0.0
                if corrected <= 0:
                    raise CCK8ImportError("reference", point=x or group)
                denominator = corrected / 100.0
            values = [(value - blank) / denominator for value in samples[group, x]]
            result.append({"group": group, "x": x, "n": len(values), "mean": mean(values),
                           "sem": stdev(values) / sqrt(len(values)) if len(values) > 1 else None,
                           "values": values})
    return result


def build_cck8_figure(sheet: dict, summary: list[dict], preset_name: str, y_label: str, x_label: str):
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.font_manager import fontManager
    from matplotlib.text import Text

    from core.plotting.style_presets import apply_matplotlib_preset, get_journal_preset, plot_style_from_preset

    preset = get_journal_preset(preset_name)
    style = plot_style_from_preset(preset)
    with rc_context():
        apply_matplotlib_preset(preset)
        figure = Figure(figsize=(6.5, 4.4), layout="constrained", facecolor="white")
        ax = figure.subplots()
        colors = cycle(style["series_colors"])
        groups = cck8_groups(sheet)
        if sheet["axis"]:
            positions = dict(sheet["axis"])
            for group, color in zip(groups, colors):
                points = {row["x"]: row for row in summary if row["group"] == group}
                ax.plot(list(positions.values()), [points[x]["mean"] if x in points else nan for x in positions],
                        color=color, marker="o", markersize=4, linewidth=1.2, label=group)
                for x, row in points.items():
                    if row["sem"] is not None:
                        ax.errorbar(positions[x], row["mean"], yerr=row["sem"], color=color, fmt="none", capsize=2)
            ax.set_xticks(list(positions.values()), list(positions), rotation=30 if len(positions) > 7 else 0)
            ax.legend(loc="best")
        else:
            for index, (row, color) in enumerate(zip(summary, colors)):
                count = len(row["values"])
                offsets = [index + .34 * (i / max(1, count - 1) - .5) for i in range(count)] if count > 1 else [index]
                ax.scatter(offsets, row["values"], color=color, s=14, alpha=.65)
                ax.errorbar(index, row["mean"], yerr=row["sem"], color="#2b2b2b", fmt="_", capsize=3)
            ax.set_xticks(range(len(groups)), groups, rotation=30 if len(groups) > 5 else 0)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)
        installed = {font.name for font in fontManager.ttflist}
        font_family = [family for family in (style["font_family"], "Microsoft YaHei", "PingFang SC",
                                             "Noto Sans CJK SC", "DejaVu Sans") if family in installed]
        for label in figure.findobj(Text):
            label.set_fontfamily(font_family)
        return figure
