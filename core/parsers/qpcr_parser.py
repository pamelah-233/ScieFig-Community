from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
import re
import unicodedata

import pandas as pd


@dataclass(frozen=True)
class QPCRParseResult:
    dataframe: pd.DataFrame
    instrument: str
    source_path: Path
    header_row: int | None
    sheet_name: str | None = None


COLUMN_ALIASES = {
    "well": ("well position", "position", "pos", "well", "well name", "孔位"),
    "sample": ("sample name", "sample", "name", "样本名称", "样本"),
    "target": ("target name", "target", "gene", "assay", "detector", "靶标", "目标基因"),
    "ct": ("ct", "cq", "cp", "crt", "c t", "c q", "ct value", "cq value", "cp value", "threshold cycle", "ct值", "cq值", "cp值"),
    "group": ("biogroup name", "biological set name", "biogroup", "group", "分组", "组别"),
    "omit": ("omit", "excluded", "exclude"),
    "include": ("include", "included"),
    "task": ("task", "content", "sample type"),
    "amp_status": ("amp status",),
    "channel": ("fluor", "reporter", "channel"),
}
REQUIRED = {"sample", "target", "ct"}
UNDETERMINED = {"", "undetermined", "undet", "no cq", "no ct", "no cp", "n/a", "#n/a", "na", "nan", "-", "--"}


def _normalized(value: object) -> str:
    header = unicodedata.normalize("NFKC", str(value))
    # Copied Excel headers can contain zero-width or directional format characters.
    header = "".join(char for char in header if unicodedata.category(char) != "Cf")
    return " ".join(header.replace("_", " ").casefold().split())


def _canonical_columns(columns: list[object]) -> dict:
    lookup = {_normalized(column): column for column in columns}
    return {field: lookup[alias] for field, aliases in COLUMN_ALIASES.items()
            if (alias := next((item for item in aliases if item in lookup), None)) is not None}


def _clean_text(series: pd.Series) -> pd.Series:
    cleaned = series.fillna("").astype(str).str.strip()
    return cleaned.mask(cleaned.str.casefold().isin({"nan", "none", "null", "<na>"}), "")


def _results_header(values: list[object]) -> bool:
    return REQUIRED.issubset(_canonical_columns(values)) or {"name", "cp", "pos"}.issubset(map(_normalized, values))


def _sheet_score(sheet: str) -> int:
    name = sheet.strip().casefold()
    if name == "results" or "quantification cq results" in name:
        return 2
    return int("result" in name or name == "target_call")


def _read_excel_table(path: Path) -> tuple[pd.DataFrame, int, str]:
    try:
        book = pd.ExcelFile(path)
    except ImportError:
        if path.suffix.lower() == ".xls":
            raise ValueError("Save this legacy .xls workbook as .xlsx before importing.") from None
        raise
    with book:
        candidates = []
        for sheet in book.sheet_names:
            name = sheet.casefold()
            if any(word in name for word in ("sample setup", "raw data", "amplification", "melt", "multicomponent", "summary", "replicate group")):
                continue
            preview = book.parse(sheet, header=None, nrows=150)
            header = next((int(index) for index, row in preview.iterrows() if _results_header(row.dropna().tolist())), None)
            if header is not None:
                candidates.append((_sheet_score(sheet), sheet, header))
        if not candidates:
            raise ValueError("No per-well Ct/Cq/Cp results sheet found. Export the quantification results with sample and target names.")
        best = max(score for score, _, _ in candidates)
        matches = [(sheet, header) for score, sheet, header in candidates if score == best]
        if len(matches) != 1:
            raise ValueError("Multiple qPCR results sheets found. Import one plate or results sheet at a time.")
        sheet, header = matches[0]
        return book.parse(sheet, header=header, keep_default_na=False), header, sheet


def _read_text_table(path: Path) -> tuple[pd.DataFrame, int, None]:
    content = path.read_bytes()
    encoding = "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        decoded = content.decode(encoding)
    except UnicodeDecodeError:
        decoded = content.decode("cp1252")
    for sep in ("\t", ",", ";"):
        rows = list(csv.reader(StringIO(decoded, newline=""), delimiter=sep))
        candidates = [index for index, row in enumerate(rows) if _results_header(row)]
        if not candidates:
            continue
        if len(candidates) != 1:
            raise ValueError("Multiple qPCR results blocks found. Export one results table at a time.")
        header = candidates[0]
        columns = rows[header]
        records = []
        for row in rows[header + 1:]:
            if len(row) == 1 and re.match(r"^\s*(?:\[.+\]|\*{2,})", row[0]):
                break
            if any(row[len(columns):]):
                raise ValueError("A results row has more fields than its qPCR header. Check the export delimiter.")
            records.append(row[:len(columns)] + [""] * max(0, len(columns) - len(row)))
        return pd.DataFrame(records, columns=columns), header, None
    raise ValueError("No per-well Ct/Cq/Cp results table found. Export the quantification results with sample and target names.")


def _detect_instrument(keys: set[str]) -> str:
    if {"cq", "fluor"}.issubset(keys):
        return "bio_rad_cfx"
    if keys.intersection({"cp", "cp value"}):
        return "roche_lightcycler"
    if {"cq confidence", "sample type"}.issubset(keys):
        return "thermo_diomni"
    if keys.intersection({"well position", "sample name", "task", "crt"}) and {"well", "well position"} & keys:
        return "applied_biosystems"
    return "generic"


def parse_qpcr_file(path: str | Path, instrument: str = "auto") -> QPCRParseResult:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix in {".csv", ".txt", ".tsv"}:
        dataframe, header_row, sheet_name = _read_text_table(source)
    elif suffix in {".xls", ".xlsx", ".xlsm"}:
        dataframe, header_row, sheet_name = _read_excel_table(source)
    else:
        raise ValueError(f"Unsupported qPCR file type: {suffix}")

    headers = list(dataframe.columns)
    names = list(map(_normalized, headers))
    canonical = _canonical_columns(headers)
    resolved_instrument = _detect_instrument(set(names)) if instrument == "auto" else instrument
    missing = REQUIRED - set(canonical)
    if resolved_instrument == "roche_lightcycler":
        missing.discard("target")
    if missing:
        raise ValueError(f"Missing required qPCR columns: {', '.join(sorted(missing))}")
    cq_headers = [key for key in names if re.sub(r"\.\d+$", "", key) in COLUMN_ALIASES["ct"]]
    if len(cq_headers) != 1:
        raise ValueError("Multiple Ct/Cq/Cp columns found. Keep the intended per-well result column.")
    if any(names.count(_normalized(canonical[field])) > 1 for field in canonical):
        raise ValueError("A qPCR column header appears more than once.")

    parsed = pd.DataFrame(index=dataframe.index)
    for field in ("well", "sample", "target", "group", "task", "channel"):
        parsed[field] = _clean_text(dataframe[canonical[field]]) if field in canonical else ""
    parsed["ct_raw"] = _clean_text(dataframe[canonical["ct"]])
    ct_text = parsed["ct_raw"].str.replace(r"^(\d+),(\d+)$", r"\1.\2", regex=True)
    numeric = pd.to_numeric(ct_text, errors="coerce")
    parsed["ct"] = numeric.where((numeric > 0) & (numeric < float("inf")))
    parsed["instrument_excluded"] = False
    for field, values in (
        ("omit", {"true", "yes", "1", "1.0", "x"}),
        ("include", {"false", "no", "0", "0.0"}),
        ("amp_status", {"no_amp", "no amp", "not amplified"}),
    ):
        if field in canonical:
            parsed["instrument_excluded"] |= _clean_text(dataframe[canonical[field]]).str.casefold().isin(values)
    # Roche Cp and some CFX exports contain readings but no target annotations.
    # Keep the readings for review without making an assay name from the dye.
    unnamed = resolved_instrument in {"bio_rad_cfx", "roche_lightcycler"} and not parsed["target"].ne("").any()
    parsed = parsed[(parsed["sample"] != "") & ((parsed["target"] != "") | unnamed)].copy()
    parsed["source_row"] = parsed.index.astype(int) + header_row + 2
    invalid = parsed["ct"].isna() & ~parsed["ct_raw"].str.casefold().isin(UNDETERMINED)
    invalid &= ~numeric.loc[parsed.index].eq(0) & ~parsed["instrument_excluded"]
    if invalid.any():
        raise ValueError(f"Invalid Ct/Cq/Cp value in results row {parsed.loc[invalid, 'source_row'].iloc[0]}.")
    if not unnamed and parsed.loc[parsed["well"].ne(""), ["well", "target"]].duplicated().any():
        raise ValueError("A well and target occur more than once. Import a single plate and result stage at a time.")
    if parsed.empty:
        raise ValueError("No labelled qPCR data rows were found.")
    return QPCRParseResult(parsed.reset_index(drop=True), resolved_instrument, source, header_row, sheet_name)
