"""Deterministic Excel extraction tests and representative Design IR structural checks.

Scope distinction:
1. Tests in the deterministic extraction section verify `scripts/parse_input.py`
   behavior (Raw Input JSON contract, coordinate traceability, edge cases, CLI).
2. The representative Design IR test validates structural schema & referential
   integrity of a sanitized AI-generated Design IR via `scripts/qa_check.py`.
   Passing structural QA does NOT prove semantic correctness of AI database design.
"""

from __future__ import annotations

import datetime as dt
import json
import zipfile
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from scripts import ir_utils, parse_input, qa_check

REPRESENTATIVE_IR_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "representative_design_ir.json"
)


def _inject_cached_formula_value(
    xlsx_path: Path,
    sheet_xml_member: str,
    cell_coord: str,
    cached_text: str,
) -> None:
    """Patch a saved `.xlsx` worksheet XML to add a `<v>` cached value for a formula cell."""
    temp_path = xlsx_path.with_suffix(".patched.xlsx")
    with zipfile.ZipFile(xlsx_path, "r") as zin, zipfile.ZipFile(temp_path, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == sheet_xml_member:
                xml_str = data.decode("utf-8")
                target = f'<c r="{cell_coord}"'
                idx = xml_str.find(target)
                assert idx != -1, f"Cell {cell_coord} not found in {sheet_xml_member}"
                f_close = xml_str.find("</f>", idx)
                assert f_close != -1, f"Formula tag not found for {cell_coord}"
                insert_pos = f_close + len("</f>")
                xml_str = xml_str[:insert_pos] + f"<v>{cached_text}</v>" + xml_str[insert_pos:]
                data = xml_str.encode("utf-8")
            zout.writestr(item, data)
    temp_path.replace(xlsx_path)


def _cell_map(sheet: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        cell["coord"]: cell
        for row in sheet["rows"]
        for cell in row["cells"]
    }


def _build_sanitized_oms_workbook(path: Path) -> Path:
    """Create a synthetic, sanitized multi-sheet OMS workbook for extraction & traceability."""
    wb = openpyxl.Workbook()

    # Sheet 1: System overview
    ws_overview = wb.active
    ws_overview.title = "Tổng quan hệ thống"
    ws_overview["A1"] = "Hệ thống Quản lý Đơn hàng (Sanitized)"
    ws_overview["A1"].font = Font(bold=True)
    ws_overview.merge_cells("A1:B1")
    ws_overview["A2"] = "Mã tài liệu"
    ws_overview["B2"] = "TKCSDL-DEMO-001"
    ws_overview["A3"] = "Phiên bản"
    ws_overview["B3"] = "0.1-draft"
    ws_overview["A4"] = "Ngày lập"
    ws_overview["B4"] = dt.date(2026, 12, 7)
    ws_overview["B4"].number_format = "yyyy-mm-dd"
    ws_overview["A5"] = "Quy ước đặt tên"
    ws_overview["B5"] = "snake_case"

    # Sheet 2: Table catalog with formula cell (missing cache) and merged banner
    ws_catalog = wb.create_sheet("Danh mục bảng")
    ws_catalog["A1"] = "Danh mục bảng dữ liệu"
    ws_catalog["A1"].font = Font(bold=True)
    ws_catalog["A1"].fill = PatternFill(fill_type="solid", fgColor="FFD9E1F2")
    ws_catalog.merge_cells("A1:D1")
    ws_catalog.append(["Tên bảng", "Phân hệ", "Mô tả", "Ghi chú"])
    ws_catalog.append(["customers", "sales", "Danh mục khách hàng", "Bảng danh mục"])
    ws_catalog.append(["orders", "sales", "Đơn hàng bán", "Bảng nghiệp vụ"])
    ws_catalog.append(["order_items", "sales", "Chi tiết dòng sản phẩm trong đơn hàng", ""])
    ws_catalog["C6"] = "Tổng số bảng"
    ws_catalog["D6"] = "=COUNTA(A3:A5)"

    # Sheet 3: Detailed columns with multi-row merged headers, comment, hyperlink, strike row
    ws_detail = wb.create_sheet("Chi tiết cột")
    ws_detail["A1"] = "Chi tiết cấu trúc cột"
    ws_detail.merge_cells("A1:I1")
    ws_detail["A2"] = "Thông tin cột"
    ws_detail.merge_cells("A2:D2")
    ws_detail["E2"] = "Ràng buộc"
    ws_detail.merge_cells("E2:G2")
    ws_detail["H2"] = "Ghi chú & Tham chiếu"
    ws_detail.merge_cells("H2:I2")

    sub_headers = [
        "Tên bảng",
        "Tên cột",
        "Kiểu dữ liệu",
        "Mô tả",
        "PK",
        "FK",
        "Nullable",
        "Ràng buộc / Ghi chú",
        "Tham chiếu",
    ]
    for idx, text in enumerate(sub_headers, start=1):
        cell = ws_detail.cell(row=3, column=idx, value=text)
        cell.font = Font(bold=True)

    rows_data = [
        [
            "customers",
            "customer_id",
            "BIGINT",
            "Khóa chính khách hàng",
            "Y",
            "N",
            "N",
            "Unique",
            "",
        ],
        [
            "customers",
            "customer_code",
            "VARCHAR(50)",
            "Mã khách hàng duy nhất",
            "N",
            "N",
            "N",
            "Unique",
            "",
        ],
        ["customers", "full_name", "VARCHAR(200)", "Họ tên khách hàng", "N", "N", "N", "", ""],
        ["orders", "order_id", "BIGINT", "Khóa chính đơn hàng", "Y", "N", "N", "Unique", ""],
        [
            "orders",
            "customer_id",
            "BIGINT",
            "Khách hàng đặt đơn",
            "N",
            "Y",
            "N",
            "",
            "customers.customer_id",
        ],
        ["orders", "order_date", "DATE", "Ngày lập đơn hàng", "N", "N", "N", "", ""],
        [
            "orders",
            "legacy_ref",
            "VARCHAR(30)",
            "Mã cũ đã bỏ",
            "N",
            "N",
            "Y",
            "Deprecated",
            "",
        ],
        [
            "order_items",
            "order_id",
            "BIGINT",
            "Tham chiếu đơn hàng",
            "Y",
            "Y",
            "N",
            "Composite PK part 1",
            "orders.order_id",
        ],
        [
            "order_items",
            "line_no",
            "INTEGER",
            "Số thứ tự dòng hàng trong đơn",
            "Y",
            "N",
            "N",
            "Composite PK part 2",
            "",
        ],
        [
            "order_items",
            "quantity",
            "INTEGER",
            "Số lượng đặt mua",
            "N",
            "N",
            "N",
            "quantity > 0",
            "",
        ],
        [
            "order_items",
            "unit_price",
            "DECIMAL(18,2)",
            "Đơn giá tại thời điểm đặt hàng",
            "N",
            "N",
            "N",
            "Snapshot price",
            "",
        ],
    ]
    for offset, row_vals in enumerate(rows_data, start=4):
        for col_idx, val in enumerate(row_vals, start=1):
            if val != "":
                ws_detail.cell(row=offset, column=col_idx, value=val)

    # Mark row 10 (legacy_ref) with strikethrough formatting
    for col_idx in range(1, 9):
        cell = ws_detail.cell(row=10, column=col_idx)
        if cell.value is not None:
            cell.font = Font(strike=True, color="FFFF0000")

    # Add a business comment on quantity constraint cell
    ws_detail["H13"].comment = Comment("Must enforce CHECK (quantity > 0)", "BA-Reviewer")

    # Add internal hyperlink from orders.customer_id reference to customers sheet
    ws_detail["I8"].hyperlink = "#'Danh mục bảng'!A3"

    # Add data validation dropdown on PK column
    dv = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    ws_detail.add_data_validation(dv)
    dv.add("E4:G14")

    # Sheet 4: Hidden lookup sheet
    ws_hidden = wb.create_sheet("Tham_chiếu_nội_bộ")
    ws_hidden.sheet_state = "hidden"
    ws_hidden["A1"] = "KeyType"
    ws_hidden["A2"] = "PK"
    ws_hidden["A3"] = "FK"
    ws_hidden["A4"] = "UK"

    # Sheet 5: Empty sample sheet (must still be preserved as empty, never silently dropped)
    wb.create_sheet("Mẫu_trống")

    wb.save(path)
    return path


# ---------------------------------------------------------------------------
# 1. Deterministic Extraction Tests (`scripts/parse_input.py`)
# ---------------------------------------------------------------------------


def test_single_sheet_workbook_extraction(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "single.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CustomSchemaTab"
    ws["A1"] = "Table"
    ws["B1"] = "Column"
    ws["A2"] = "users"
    ws["B2"] = "user_id"
    wb.save(xlsx_path)

    raw = parse_input.extract_workbook(xlsx_path)
    assert raw["raw_input_version"] == "1.0.0"
    assert raw["source"]["file"] == "single.xlsx"
    assert raw["source"]["format"] == "xlsx"
    assert len(raw["source"]["content_sha256"]) == 64
    assert raw["summary"]["sheet_count"] == 1
    assert raw["summary"]["visible_sheet_count"] == 1
    assert raw["summary"]["hidden_sheet_count"] == 0

    sheet = raw["sheets"][0]
    assert sheet["index"] == 0
    assert sheet["name"] == "CustomSchemaTab"
    assert sheet["visibility"] == "visible"
    assert sheet["is_empty"] is False
    assert sheet["used_range"] == "A1:B2"
    cells = _cell_map(sheet)
    assert cells["A2"]["value"] == "users"
    assert cells["B2"]["coord"] == "B2"
    assert cells["B2"]["row"] == 2
    assert cells["B2"]["col"] == 2
    assert cells["B2"]["col_letter"] == "B"


def test_multi_sheet_renamed_and_reordered_worksheets(tmp_path: Path) -> None:
    wb1_path = tmp_path / "order_a.xlsx"
    wb2_path = tmp_path / "order_b.xlsx"

    wb1 = openpyxl.Workbook()
    ws_first = wb1.active
    ws_first.title = "Catalog_V1"
    ws_first["A1"] = "orders"
    ws_second = wb1.create_sheet("Columns_V1")
    ws_second["A1"] = "order_id"
    wb1.save(wb1_path)

    # Reordered and arbitrarily renamed tabs
    wb2 = openpyxl.Workbook()
    ws_b1 = wb2.active
    ws_b1.title = "Z_Chi_tiet_doi_ten"
    ws_b1["A1"] = "order_id"
    ws_b2 = wb2.create_sheet("A_Tong_hop_doi_ten")
    ws_b2["A1"] = "orders"
    wb2.save(wb2_path)

    raw1 = parse_input.extract_workbook(wb1_path)
    raw2 = parse_input.extract_workbook(wb2_path)

    assert [(s["index"], s["name"]) for s in raw1["sheets"]] == [
        (0, "Catalog_V1"),
        (1, "Columns_V1"),
    ]
    assert [(s["index"], s["name"]) for s in raw2["sheets"]] == [
        (0, "Z_Chi_tiet_doi_ten"),
        (1, "A_Tong_hop_doi_ten"),
    ]
    assert _cell_map(raw2["sheets"][0])["A1"]["value"] == "order_id"
    assert _cell_map(raw2["sheets"][1])["A1"]["value"] == "orders"


def test_merged_cells_and_multi_row_headers_without_silent_propagation(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "merged_headers.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Headers"
    ws["A1"] = "Định nghĩa trường"
    ws.merge_cells("A1:B1")
    ws["C1"] = "Ràng buộc"
    ws.merge_cells("C1:D1")
    ws["A2"] = "Tên cột"
    ws["B2"] = "Kiểu"
    ws["C2"] = "PK"
    ws["D2"] = "FK"
    ws["A3"] = "id"
    ws["B3"] = "BIGINT"
    ws["C3"] = "Y"
    ws["D3"] = "N"
    wb.save(xlsx_path)

    raw = parse_input.extract_workbook(xlsx_path)
    sheet = raw["sheets"][0]
    assert sheet["merged_cells"] == [
        {"range": "A1:B1", "anchor": "A1", "min_row": 1, "max_row": 1, "min_col": 1, "max_col": 2},
        {"range": "C1:D1", "anchor": "C1", "min_row": 1, "max_row": 1, "min_col": 3, "max_col": 4},
    ]

    cells = _cell_map(sheet)
    assert cells["A1"]["value"] == "Định nghĩa trường"
    assert cells["A1"]["merged_range"] == "A1:B1"
    assert cells["C1"]["value"] == "Ràng buộc"
    assert cells["C1"]["merged_range"] == "C1:D1"
    # Non-anchor merged cells MUST NOT have silently propagated values
    assert "B1" not in cells
    assert "D1" not in cells
    # Second header row preserved intact
    assert [cells[c]["value"] for c in ("A2", "B2", "C2", "D2")] == [
        "Tên cột",
        "Kiểu",
        "PK",
        "FK",
    ]


def test_vietnamese_unicode_and_empty_rows_and_cells(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "unicode_sparse.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tiếng Việt — Bảng"
    ws["A1"] = "Hóa đơn điện tử — Đã duyệt ✓"
    # Leave rows 2..4 empty and column B empty
    ws["C5"] = "Ghi chú: không dấu & có dấu (ă, â, đ, ê, ô, ơ, ư)"
    # Create an empty cell far below with only formatting; must NOT inflate exported rows
    ws["Z500"].font = Font(bold=True)
    wb.save(xlsx_path)

    raw = parse_input.extract_workbook(xlsx_path)
    sheet = raw["sheets"][0]
    assert sheet["name"] == "Tiếng Việt — Bảng"
    assert sheet["used_range"] == "A1:C5"
    assert sheet["non_empty_row_count"] == 2
    assert sheet["non_empty_cell_count"] == 2
    assert [r["row"] for r in sheet["rows"]] == [1, 5]
    cells = _cell_map(sheet)
    assert cells["A1"]["value"] == "Hóa đơn điện tử — Đã duyệt ✓"
    assert cells["C5"]["value"] == "Ghi chú: không dấu & có dấu (ă, â, đ, ê, ô, ơ, ư)"
    assert "Z500" not in cells


def test_formula_cells_with_present_and_missing_cached_values(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "formulas.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Formulas"
    ws["A1"] = 10
    ws["B1"] = 20
    ws["C1"] = "=A1+B1"  # Will receive injected cached value 30
    ws["D1"] = "=SUM(A1:B1)"  # Remains without cached value
    wb.save(xlsx_path)

    _inject_cached_formula_value(xlsx_path, "xl/worksheets/sheet1.xml", "C1", "30")

    raw = parse_input.extract_workbook(xlsx_path)
    assert raw["summary"]["formula_cell_count"] == 2
    assert raw["summary"]["formula_cells_missing_cache"] == 1
    assert any("no cached value" in w for w in raw["warnings"])

    cells = _cell_map(raw["sheets"][0])
    # Formula with cached value
    assert cells["C1"]["value_type"] == "formula"
    assert cells["C1"]["formula"] == "=A1+B1"
    assert cells["C1"]["cached_value"] == 30
    assert cells["C1"]["cached_value_type"] == "integer"
    assert cells["C1"]["cached_value_available"] is True
    assert cells["C1"]["value"] == 30

    # Formula with missing cached value — must NOT fabricate result
    assert cells["D1"]["value_type"] == "formula"
    assert cells["D1"]["formula"] == "=SUM(A1:B1)"
    assert cells["D1"]["cached_value"] is None
    assert cells["D1"]["cached_value_type"] is None
    assert cells["D1"]["cached_value_available"] is False
    assert cells["D1"]["value"] is None


def test_date_datetime_time_and_numeric_values(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "types.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Types"
    ws["A1"] = 42
    ws["B1"] = 3.14159
    ws["C1"] = True
    ws["D1"] = False
    ws["E1"] = dt.date(2026, 5, 19)
    ws["E1"].number_format = "yyyy-mm-dd"
    ws["F1"] = dt.datetime(2026, 5, 19, 14, 30, 0)
    ws["G1"] = dt.time(9, 15, 0)
    wb.save(xlsx_path)

    raw = parse_input.extract_workbook(xlsx_path)
    cells = _cell_map(raw["sheets"][0])
    assert cells["A1"]["value"] == 42
    assert cells["A1"]["value_type"] == "integer"
    assert cells["B1"]["value"] == pytest.approx(3.14159)
    assert cells["B1"]["value_type"] == "float"
    assert cells["C1"]["value"] is True
    assert cells["C1"]["value_type"] == "boolean"
    assert cells["D1"]["value"] is False
    assert cells["D1"]["value_type"] == "boolean"
    assert cells["E1"]["value_type"] in {"date", "datetime"}
    assert cells["E1"]["value"].startswith("2026-05-19")
    assert cells["E1"]["formatting"]["number_format"] == "yyyy-mm-dd"
    assert cells["F1"]["value_type"] == "datetime"
    assert cells["F1"]["value"] == "2026-05-19T14:30:00"
    assert cells["G1"]["value_type"] == "time"
    assert cells["G1"]["value"] == "09:15:00"


def test_hidden_and_very_hidden_worksheets_are_preserved(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "visibility.xlsx"
    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "Main"
    ws_vis["A1"] = "active"

    ws_hid = wb.create_sheet("HiddenLookup")
    ws_hid.sheet_state = "hidden"
    ws_hid["A1"] = "enum_val"

    ws_vhid = wb.create_sheet("VeryHiddenArchive")
    ws_vhid.sheet_state = "veryHidden"
    ws_vhid["A1"] = "archived_table"

    wb.save(xlsx_path)

    raw = parse_input.extract_workbook(xlsx_path)
    assert raw["summary"]["sheet_count"] == 3
    assert raw["summary"]["visible_sheet_count"] == 1
    assert raw["summary"]["hidden_sheet_count"] == 2
    assert [(s["name"], s["visibility"]) for s in raw["sheets"]] == [
        ("Main", "visible"),
        ("HiddenLookup", "hidden"),
        ("VeryHiddenArchive", "veryHidden"),
    ]
    assert _cell_map(raw["sheets"][1])["A1"]["value"] == "enum_val"
    assert _cell_map(raw["sheets"][2])["A1"]["value"] == "archived_table"


def test_missing_unsupported_and_corrupt_files_raise_clear_errors(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(parse_input.WorkbookExtractionError, match="not found"):
        parse_input.extract_workbook(tmp_path / "does_not_exist.xlsx")

    # Directory instead of file
    with pytest.raises(parse_input.WorkbookExtractionError, match="not a file"):
        parse_input.extract_workbook(tmp_path)

    # Unsupported extension (.csv, .xls)
    csv_path = tmp_path / "input.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(parse_input.WorkbookExtractionError, match="Unsupported workbook format"):
        parse_input.extract_workbook(csv_path)

    # Corrupt .xlsx file
    corrupt_path = tmp_path / "corrupt.xlsx"
    corrupt_path.write_bytes(b"not a valid zip archive")
    with pytest.raises(parse_input.WorkbookExtractionError, match="Failed to read workbook"):
        parse_input.extract_workbook(corrupt_path)

    # Unknown --sheet filter
    valid_path = tmp_path / "valid.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "SheetA"
    wb.save(valid_path)
    with pytest.raises(parse_input.WorkbookExtractionError, match="not found"):
        parse_input.extract_workbook(valid_path, sheet_names=["NoSuchSheet"])


def test_deterministic_json_output_and_cli_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    xlsx_path = _build_sanitized_oms_workbook(tmp_path / "sanitized_oms_input.xlsx")
    out_a = tmp_path / "raw_a.json"
    out_b = tmp_path / "raw_b.json"

    monkeypatch.setattr(
        "sys.argv",
        ["parse_input.py", "--input", str(xlsx_path), "--output", str(out_a)],
    )
    parse_input.main()

    monkeypatch.setattr(
        "sys.argv",
        ["parse_input.py", "--input", str(xlsx_path), "--output", str(out_b)],
    )
    parse_input.main()

    text_a = out_a.read_text(encoding="utf-8")
    text_b = out_b.read_text(encoding="utf-8")
    assert text_a == text_b
    assert ir_utils.compute_content_hash(json.loads(text_a)) == ir_utils.compute_content_hash(
        json.loads(text_b)
    )

    # Verify comments, hyperlinks, formatting, data validations, and empty sheet preservation
    raw = json.loads(text_a)
    sheets_by_name = {s["name"]: s for s in raw["sheets"]}
    assert sheets_by_name["Mẫu_trống"]["is_empty"] is True
    assert sheets_by_name["Mẫu_trống"]["used_range"] is None
    assert sheets_by_name["Mẫu_trống"]["rows"] == []

    detail_sheet = sheets_by_name["Chi tiết cột"]
    detail_cells = _cell_map(detail_sheet)
    assert detail_cells["A10"]["formatting"]["strike"] is True
    assert detail_cells["A10"]["formatting"]["font_color"] == "#FF0000"
    assert detail_cells["H13"]["comment"]["text"] == "Must enforce CHECK (quantity > 0)"
    assert detail_cells["H13"]["comment"]["author"] == "BA-Reviewer"
    assert detail_cells["I8"]["hyperlink"]["target"] == "#'Danh mục bảng'!A3"
    assert len(detail_sheet["data_validations"]) == 1
    assert detail_sheet["data_validations"][0]["formula1"] == '"Y,N"'


# ---------------------------------------------------------------------------
# 2. Representative AI-Generated Design IR Validation (Structural QA Only)
# ---------------------------------------------------------------------------


def test_representative_design_ir_passes_design_stage_qa_and_traces_to_raw_input(
    tmp_path: Path,
) -> None:
    """Verify structural QA and source-coordinate traceability of the sanitized Design IR example.

    Note: This test checks IR schema conformance, referential integrity, and
    source-reference consistency against extracted Raw Input JSON. It does NOT
    prove semantic correctness of AI database design decisions.
    """
    xlsx_path = _build_sanitized_oms_workbook(tmp_path / "sanitized_oms_input.xlsx")
    raw = parse_input.extract_workbook(xlsx_path)
    sheets_by_name = {s["name"]: s for s in raw["sheets"]}

    design_ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    ir_utils.validate_ir_schema(design_ir)

    report = qa_check.evaluate_qa(design_ir, stage="design")
    assert report.passed, f"Unexpected design-stage QA errors: {report.errors}"
    assert report.errors == []
    # Unknown target_dbms is surfaced explicitly as a warning rather than defaulting to PostgreSQL.
    assert {w.code for w in report.warnings} == {"QA-DBMS-UNKNOWN"}

    # Verify every Excel source reference in the Design IR resolves to an actual extracted sheet.
    excel_sources: list[dict[str, Any]] = []
    excel_sources.extend(s for s in design_ir.get("sources", []) if s.get("source_type") == "excel")
    for tbl in design_ir["tables"]:
        excel_sources.extend(s for s in tbl.get("sources", []) if s.get("source_type") == "excel")
        for col in tbl["columns"]:
            excel_sources.extend(
                s for s in col.get("sources", []) if s.get("source_type") == "excel"
            )
    for finding in design_ir.get("findings", []):
        excel_sources.extend(
            s for s in finding.get("sources", []) if s.get("source_type") == "excel"
        )

    assert len(excel_sources) >= 10
    for src in excel_sources:
        assert src["file"] == raw["source"]["file"]
        sheet_name = src["sheet"]
        assert sheet_name in sheets_by_name, f"Referenced sheet '{sheet_name}' not in Raw Input"
        start_coord = src["location"].split(":")[0]
        sheet_cells = _cell_map(sheets_by_name[sheet_name])
        assert start_coord in sheet_cells, (
            f"Start coordinate '{start_coord}' not found in extracted sheet '{sheet_name}'"
        )
