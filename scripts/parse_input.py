"""Deterministic Excel workbook extractor producing Raw Input JSON.

Extracts workbook structure, worksheet metadata, non-empty cells, coordinates,
original values/types, formulas with available cached values, merged cell ranges,
comments, hyperlinks, data validations, and meaningful cell formatting into a
traceable Raw Input JSON contract separate from the Design IR.

Does NOT execute formulas, macros, or external links; does NOT infer database
entities, relationships, or Design IR structures; and does NOT silently discard
hidden, empty, or unknown worksheets.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import compute_file_sha256, save_json  # noqa: E402

RAW_INPUT_VERSION = "1.0.0"
SUPPORTED_EXTENSIONS = {".xlsx", ".xlsm"}


class WorkbookExtractionError(Exception):
    """Raised when an input workbook cannot be validated or read safely."""


# `compute_file_sha256` is imported from `scripts.ir_utils`.


def _extract_color_hex(color: Any, *, ignore_rgb: set[str]) -> str | None:
    """Return `#RRGGBB` or `theme:<idx>` when a non-default explicit color is set."""
    if color is None:
        return None
    color_type = getattr(color, "type", None)
    if color_type == "rgb":
        rgb = getattr(color, "rgb", None)
        if isinstance(rgb, str) and len(rgb) == 8:
            upper = rgb.upper()
            if upper in ignore_rgb:
                return None
            return f"#{upper[2:]}"
        if isinstance(rgb, str) and len(rgb) == 6:
            upper = f"FF{rgb.upper()}"
            if upper in ignore_rgb:
                return None
            return f"#{rgb.upper()}"
    elif color_type == "theme":
        theme = getattr(color, "theme", None)
        if isinstance(theme, int):
            tint = getattr(color, "tint", 0.0) or 0.0
            if tint:
                return f"theme:{theme}:tint={round(float(tint), 3)}"
            return f"theme:{theme}"
    return None


def _extract_formatting(cell: Any) -> dict[str, Any] | None:
    """Extract only formatting metadata that can carry input semantics."""
    fmt: dict[str, Any] = {}

    font = getattr(cell, "font", None)
    if font is not None:
        if font.bold:
            fmt["bold"] = True
        if font.italic:
            fmt["italic"] = True
        if font.strike:
            fmt["strike"] = True
        font_color = _extract_color_hex(
            font.color,
            ignore_rgb={"00000000", "FF000000"},
        )
        # Skip default theme font colors (0=white background, 1=black text)
        if font_color and font_color not in {"theme:0", "theme:1"}:
            fmt["font_color"] = font_color

    fill = getattr(cell, "fill", None)
    if fill is not None and getattr(fill, "fill_type", None) == "solid":
        fill_color = _extract_color_hex(
            getattr(fill, "fgColor", None),
            ignore_rgb={"00000000", "FFFFFFFF"},
        )
        if fill_color:
            fmt["fill_color"] = fill_color

    number_format = getattr(cell, "number_format", None)
    if isinstance(number_format, str) and number_format and number_format != "General":
        fmt["number_format"] = number_format

    return fmt or None


def _serialize_scalar(value: Any, *, data_type: str | None = None) -> tuple[Any, str]:
    """Serialize a non-formula Excel value into a JSON-safe value and explicit type tag."""
    if value is None:
        return None, "empty"
    if isinstance(value, bool):
        return value, "boolean"
    if isinstance(value, int):
        return value, "integer"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return str(value), "error"
        return value, "float"
    if isinstance(value, dt.datetime):
        return value.isoformat(), "datetime"
    if isinstance(value, dt.date):
        return value.isoformat(), "date"
    if isinstance(value, dt.time):
        return value.isoformat(), "time"
    if isinstance(value, dt.timedelta):
        return str(value), "duration"
    if isinstance(value, str):
        if data_type == "e":
            return value, "error"
        return value, "string"
    return str(value), "string"


def _extract_formula_expression(value: Any, *, data_type: str | None) -> tuple[str | None, bool]:
    """Return `(formula_text, is_array_formula)` if the cell holds an Excel formula."""
    if data_type == "f":
        if isinstance(value, str):
            return value, False
        text = getattr(value, "text", None)
        if isinstance(text, str):
            return text, True
        return str(value), False
    text = getattr(value, "text", None)
    if isinstance(text, str) and text.startswith("="):
        return text, True
    return None, False


def _extract_comment(cell: Any) -> dict[str, Any] | None:
    comment = getattr(cell, "comment", None)
    if comment is None:
        return None
    text = getattr(comment, "text", None)
    if text is None or text == "":
        return None
    entry: dict[str, Any] = {"text": str(text)}
    author = getattr(comment, "author", None)
    if author:
        entry["author"] = str(author)
    return entry


def _extract_hyperlink(cell: Any) -> dict[str, Any] | None:
    hyperlink = getattr(cell, "hyperlink", None)
    if hyperlink is None:
        return None
    entry: dict[str, Any] = {}
    if getattr(hyperlink, "target", None):
        entry["target"] = str(hyperlink.target)
    if getattr(hyperlink, "location", None):
        entry["location"] = str(hyperlink.location)
    if getattr(hyperlink, "tooltip", None):
        entry["tooltip"] = str(hyperlink.tooltip)
    return entry or None


def _extract_data_validations(ws: Any) -> list[dict[str, Any]]:
    """Extract worksheet data validation rules (e.g., dropdown lists) deterministically."""
    validations: list[dict[str, Any]] = []
    dv_container = getattr(ws, "data_validations", None)
    if dv_container is None:
        return validations
    for dv in getattr(dv_container, "dataValidation", []) or []:
        item: dict[str, Any] = {
            "type": dv.type or "unknown",
            "sqref": str(dv.sqref),
        }
        if dv.formula1 is not None:
            item["formula1"] = str(dv.formula1)
        if dv.formula2 is not None:
            item["formula2"] = str(dv.formula2)
        if dv.allow_blank is not None:
            item["allow_blank"] = bool(dv.allow_blank)
        validations.append(item)
    validations.sort(key=lambda d: (d["sqref"], d["type"], d.get("formula1", "")))
    return validations


def _validate_workbook_path(input_path: Path) -> Path:
    if not input_path.exists():
        raise WorkbookExtractionError(f"Input workbook not found: {input_path}")
    if not input_path.is_file():
        raise WorkbookExtractionError(f"Input path is not a file: {input_path}")
    ext = input_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise WorkbookExtractionError(
            f"Unsupported workbook format '{ext or '<none>'}' for '{input_path.name}'. "
            f"Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )
    return input_path


def extract_workbook(
    input_path: str | Path,
    sheet_names: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically extract an Excel workbook into Raw Input JSON.

    Args:
        input_path: Path to a `.xlsx` or `.xlsm` workbook.
        sheet_names: Optional list of worksheet names to extract. When omitted,
            all worksheets (including hidden and empty sheets) are extracted in
            original workbook tab order.

    Returns:
        Dictionary conforming to the Raw Input JSON contract (`raw_input_version: 1.0.0`).
    """
    try:
        import openpyxl
        from openpyxl.utils import get_column_letter
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as exc:  # pragma: no cover - environment dependency guard
        raise WorkbookExtractionError(
            "openpyxl is required to extract Excel workbooks. Install it with: pip install openpyxl"
        ) from exc

    path = _validate_workbook_path(Path(input_path))
    # Bound decompressed XML before openpyxl materializes two workbook views.
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 256 * 1024 * 1024:
                raise WorkbookExtractionError(
                    "Workbook expands beyond the 256 MiB extraction limit."
                )
    except (zipfile.BadZipFile, OSError) as exc:
        raise WorkbookExtractionError(f"Failed to read workbook '{path.name}': {exc}") from exc
    content_sha256 = compute_file_sha256(path)
    file_size_bytes = path.stat().st_size

    try:
        wb_formula = openpyxl.load_workbook(
            path,
            data_only=False,
            keep_vba=False,
            keep_links=False,
        )
        wb_values = openpyxl.load_workbook(
            path,
            data_only=True,
            keep_vba=False,
            keep_links=False,
        )
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ParseError, OSError) as exc:
        raise WorkbookExtractionError(f"Failed to read workbook '{path.name}': {exc}") from exc

    try:
        all_sheet_names = list(wb_formula.sheetnames)
        if sheet_names is not None:
            missing = [name for name in sheet_names if name not in all_sheet_names]
            if missing:
                raise WorkbookExtractionError(
                    f"Requested worksheet(s) not found in '{path.name}': {missing}. "
                    f"Available sheets: {all_sheet_names}"
                )
            selected_names = [name for name in all_sheet_names if name in set(sheet_names)]
        else:
            selected_names = all_sheet_names

        warnings: list[str] = []
        if path.suffix.lower() == ".xlsm":
            warnings.append(
                "Macro-enabled workbook (.xlsm) loaded with keep_vba=False; "
                "macros are not executed."
            )

        sheets_out: list[dict[str, Any]] = []
        visible_count = 0
        hidden_count = 0
        total_formula_cells = 0
        total_missing_cache = 0

        for name in selected_names:
            tab_index = all_sheet_names.index(name)
            ws_f = wb_formula[name]
            ws_v = wb_values[name]
            if not hasattr(ws_f, "merged_cells"):
                warnings.append(f"Skipped non-worksheet tab '{name}' (Chartsheet).")
                continue

            visibility = getattr(ws_f, "sheet_state", "visible") or "visible"
            if visibility == "visible":
                visible_count += 1
            else:
                hidden_count += 1

            merged_ranges_out: list[dict[str, Any]] = []
            anchor_to_merged_range: dict[str, str] = {}
            for mrange in sorted(
                ws_f.merged_cells.ranges,
                key=lambda r: (r.min_row, r.min_col, r.max_row, r.max_col),
            ):
                anchor_coord = f"{get_column_letter(mrange.min_col)}{mrange.min_row}"
                range_str = str(mrange)
                merged_ranges_out.append(
                    {
                        "range": range_str,
                        "anchor": anchor_coord,
                        "min_row": int(mrange.min_row),
                        "max_row": int(mrange.max_row),
                        "min_col": int(mrange.min_col),
                        "max_col": int(mrange.max_col),
                    }
                )
                anchor_to_merged_range[anchor_coord] = range_str

            # Collect only populated cells without scanning unbounded blank grids.
            populated_by_row: dict[int, list[dict[str, Any]]] = {}
            min_used_row: int | None = None
            max_used_row: int | None = None
            min_used_col: int | None = None
            max_used_col: int | None = None

            # Use openpyxl's stored cell map when available to avoid traversing millions
            # of unpopulated coordinates in sheets with stray formatting dimensions.
            if hasattr(ws_f, "_cells"):
                cell_iter = [ws_f._cells[pos] for pos in sorted(ws_f._cells.keys())]
            else:
                cell_iter = [
                    cell
                    for row in ws_f.iter_rows(
                        min_row=1,
                        max_row=ws_f.max_row or 0,
                        min_col=1,
                        max_col=ws_f.max_column or 0,
                    )
                    for cell in row
                ]

            for cell in cell_iter:
                row_idx = int(cell.row)
                col_idx = int(cell.column)
                coord = cell.coordinate
                formula_expr, is_array_formula = _extract_formula_expression(
                    cell.value, data_type=getattr(cell, "data_type", None)
                )
                comment = _extract_comment(cell)
                hyperlink = _extract_hyperlink(cell)

                # Skip genuinely blank cells (no value, formula, comment, or hyperlink).
                if (
                    formula_expr is None
                    and cell.value is None
                    and comment is None
                    and hyperlink is None
                ):
                    continue

                col_letter = get_column_letter(col_idx)
                cell_entry: dict[str, Any] = {
                    "coord": coord,
                    "row": row_idx,
                    "col": col_idx,
                    "col_letter": col_letter,
                }

                if formula_expr is not None:
                    total_formula_cells += 1
                    val_cell = ws_v.cell(row=row_idx, column=col_idx)
                    raw_cached = val_cell.value
                    if raw_cached is None:
                        total_missing_cache += 1
                        cell_entry["value"] = None
                        cell_entry["value_type"] = "formula"
                        cell_entry["formula"] = formula_expr
                        cell_entry["cached_value"] = None
                        cell_entry["cached_value_type"] = None
                        cell_entry["cached_value_available"] = False
                    else:
                        cached_val, cached_type = _serialize_scalar(
                            raw_cached,
                            data_type=getattr(val_cell, "data_type", None),
                        )
                        cell_entry["value"] = cached_val
                        cell_entry["value_type"] = "formula"
                        cell_entry["formula"] = formula_expr
                        cell_entry["cached_value"] = cached_val
                        cell_entry["cached_value_type"] = cached_type
                        cell_entry["cached_value_available"] = True
                    if is_array_formula:
                        cell_entry["is_array_formula"] = True
                else:
                    serialized_val, value_type = _serialize_scalar(
                        cell.value,
                        data_type=getattr(cell, "data_type", None),
                    )
                    cell_entry["value"] = serialized_val
                    cell_entry["value_type"] = value_type

                if coord in anchor_to_merged_range:
                    cell_entry["merged_range"] = anchor_to_merged_range[coord]
                if comment is not None:
                    cell_entry["comment"] = comment
                if hyperlink is not None:
                    cell_entry["hyperlink"] = hyperlink
                formatting = _extract_formatting(cell)
                if formatting is not None:
                    cell_entry["formatting"] = formatting

                populated_by_row.setdefault(row_idx, []).append(cell_entry)

                min_used_row = row_idx if min_used_row is None else min(min_used_row, row_idx)
                max_used_row = row_idx if max_used_row is None else max(max_used_row, row_idx)
                min_used_col = col_idx if min_used_col is None else min(min_used_col, col_idx)
                max_used_col = col_idx if max_used_col is None else max(max_used_col, col_idx)

            # Include merged cell extents in the compact used_range when non-empty.
            for mr in merged_ranges_out:
                min_used_row = (
                    mr["min_row"] if min_used_row is None else min(min_used_row, mr["min_row"])
                )
                max_used_row = (
                    mr["max_row"] if max_used_row is None else max(max_used_row, mr["max_row"])
                )
                min_used_col = (
                    mr["min_col"] if min_used_col is None else min(min_used_col, mr["min_col"])
                )
                max_used_col = (
                    mr["max_col"] if max_used_col is None else max(max_used_col, mr["max_col"])
                )

            rows_out: list[dict[str, Any]] = []
            non_empty_cell_count = 0
            for row_idx in sorted(populated_by_row):
                cells_in_row = sorted(populated_by_row[row_idx], key=lambda c: c["col"])
                non_empty_cell_count += len(cells_in_row)
                rows_out.append({"row": row_idx, "cells": cells_in_row})

            used_range: str | None = None
            if (
                min_used_row is not None
                and max_used_row is not None
                and min_used_col is not None
                and max_used_col is not None
            ):
                start_ref = f"{get_column_letter(min_used_col)}{min_used_row}"
                end_ref = f"{get_column_letter(max_used_col)}{max_used_row}"
                used_range = f"{start_ref}:{end_ref}"

            data_validations = _extract_data_validations(ws_f)
            is_empty = non_empty_cell_count == 0 and len(merged_ranges_out) == 0

            sheet_entry: dict[str, Any] = {
                "index": tab_index,
                "name": name,
                "visibility": visibility,
                "is_empty": is_empty,
                "used_range": used_range,
                "non_empty_row_count": len(rows_out),
                "non_empty_cell_count": non_empty_cell_count,
                "merged_cells": merged_ranges_out,
                "data_validations": data_validations,
                "rows": rows_out,
            }
            sheets_out.append(sheet_entry)

        if total_missing_cache > 0:
            warnings.append(
                f"{total_missing_cache} formula cell(s) have no cached value in the workbook; "
                "formulas are not evaluated. Open and save in Excel to refresh important values."
            )

        return {
            "raw_input_version": RAW_INPUT_VERSION,
            "source": {
                "file": path.name,
                "format": path.suffix.lower().lstrip("."),
                "content_sha256": content_sha256,
                "file_size_bytes": file_size_bytes,
            },
            "summary": {
                "sheet_count": len(sheets_out),
                "visible_sheet_count": visible_count,
                "hidden_sheet_count": hidden_count,
                "formula_cell_count": total_formula_cells,
                "formula_cells_missing_cache": total_missing_cache,
            },
            "warnings": warnings,
            "sheets": sheets_out,
        }
    finally:
        wb_formula.close()
        wb_values.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract an Excel workbook deterministically into Raw Input JSON."
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to the Input CSDL Excel workbook (.xlsx or .xlsm)",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output path for the extracted Raw Input JSON",
    )
    parser.add_argument(
        "--sheet",
        action="append",
        dest="sheets",
        default=None,
        help="Optional worksheet name(s) to extract (default: extract all sheets)",
    )
    args = parser.parse_args()

    try:
        raw_input = extract_workbook(args.input, sheet_names=args.sheets)
        out_path = save_json(raw_input, args.output)
    except (WorkbookExtractionError, OSError, ValueError) as exc:
        import json

        print(
            json.dumps({"error": "INPUT-WORKBOOK", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)
    summary = raw_input["summary"]
    print(
        f"Extracted {summary['sheet_count']} sheet(s) "
        f"({summary['visible_sheet_count']} visible, {summary['hidden_sheet_count']} hidden) "
        f"from '{raw_input['source']['file']}' -> {out_path}"
    )
    for warning in raw_input["warnings"]:
        print(f"Warning: {warning}", file=sys.stderr)


if __name__ == "__main__":
    # Agent tools capture pipes; Windows locale encodings may reject Unicode paths.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
