"""Unit tests for Google Sheets snapshot ingestion and 3-way revision reconciliation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from scripts import fetch_sheet

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "fetch_sheet.py"


def _make_workbook_with_revision_log(path: Path, rows: list[list[object]]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tổng quan"
    ws.append(["TÀI LIỆU INPUT CSDL"])
    ws.append([])
    ws.append(["Phiên bản", "Ngày cập nhật", "Người sửa", "Nội dung thay đổi"])
    for r in rows:
        ws.append(r)
    ws_tbl = wb.create_sheet("member")
    ws_tbl.append(["Tên cột", "Kiểu dữ liệu", "Bắt buộc"])
    ws_tbl.append(["id", "BIGINT", "x"])
    ws_tbl.append(["full_name", "VARCHAR", "x"])
    wb.save(path)
    return path


def test_parse_google_sheet_url_standard_and_gid() -> None:
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit?gid=9876#gid=9876"
    parsed = fetch_sheet.parse_google_sheet_url(url)
    assert parsed["file_id"] == "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
    assert parsed["gid"] == "9876"
    assert parsed["export_xlsx_url"] == (
        "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/export?format=xlsx"
    )


def test_parse_google_sheet_url_rejects_non_sheet_url() -> None:
    with pytest.raises(ValueError, match="Not a recognized Google Sheets URL"):
        fetch_sheet.parse_google_sheet_url("https://example.com/file.xlsx")


def test_fetch_cli_viewer_snapshot_extracts_revisions_and_discloses_limitation(
    tmp_path: Path,
) -> None:
    src_xlsx = _make_workbook_with_revision_log(
        tmp_path / "exported.xlsx",
        [
            ["1.0", "2026-11-01", "BA A", "Khởi tạo danh mục bảng member"],
            ["1.1", "2026-12-09", "BA B", "Thêm trường decision_date vào bảng member"],
        ],
    )
    out_dir = tmp_path / "sheet_work"
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit"

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "fetch",
            "--url",
            url,
            "--output-dir",
            str(out_dir),
            "--snapshot",
            str(src_xlsx),
            "--access-level",
            "viewer",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["source_sheet"]["access_level"] == "viewer"
    assert data["source_sheet"]["revision_source"] == "sheet_tab"
    assert data["source_sheet"]["revision_id"] == "1.1"
    assert data["source_sheet"]["modified_time"] == "2026-12-09"
    assert any("Viewer-only" in lim for lim in data["source_sheet"]["limitations"])
    assert len(data["in_sheet_revisions"]) == 2
    assert data["in_sheet_revisions"][1]["sheet"] == "Tổng quan"
    assert data["in_sheet_revisions"][1]["row"] == 5
    assert Path(data["snapshot_path"]).is_file()
    assert Path(data["meta_path"]).is_file()


def test_reconcile_3way_detects_matched_unsynced_and_missing_sheet_log() -> None:
    sheet_revs = [
        {
            "sheet": "Tổng quan",
            "row": 4,
            "version": "1.0",
            "date": "2026-11-01",
            "description": "Khởi tạo",
        },
        {
            "sheet": "Tổng quan",
            "row": 5,
            "version": "1.1",
            "date": "2026-12-01",
            "description": "Thêm cột A",
        },
        {
            "sheet": "Tổng quan",
            "row": 6,
            "version": "1.2",
            "date": "2026-12-09",
            "description": "Thêm cột B",
        },
    ]
    prev_docx_revs = [
        {
            "change_date": "2026-11-01",
            "change_type": "A",
            "old_version": "N/A",
            "new_version": "1.0",
            "change_desc": "Tạo mới",
        }
    ]
    diff_report = {"changes": [{"category": "column_added", "target_table": "member"}]}

    report = fetch_sheet.reconcile_revisions(
        sheet_revisions=sheet_revs,
        prev_docx_revisions=prev_docx_revs,
        diff_report=diff_report,
        source_sheet={"access_level": "viewer", "content_sha256": "hash_new"},
        prev_source_sheet={"access_level": "viewer", "content_sha256": "hash_old"},
    )
    assert report["snapshot_changed"] is True
    assert report["source_sheet_read_only"] is True
    assert len(report["matched_entries"]) == 1
    assert len(report["sheet_entries_not_in_docx"]) == 2
    codes = {d["code"] for d in report["discrepancies"]}
    assert "REV-MULTIPLE-UNSYNCED-SHEET-VERSIONS" in codes
    assert any("Viewer-only" in lim for lim in report["limitations"])

    # Schema changed in diff_ir but Sheet tab has no new entry beyond what DOCX already had.
    report_missing_log = fetch_sheet.reconcile_revisions(
        sheet_revisions=[sheet_revs[0]],
        prev_docx_revisions=prev_docx_revs,
        diff_report=diff_report,
        source_sheet={"access_level": "viewer", "content_sha256": "hash_new"},
    )
    assert "REV-SCHEMA-CHANGED-NO-SHEET-LOG" in {
        d["code"] for d in report_missing_log["discrepancies"]
    }


def test_build_revision_entries_from_sheet_unifies_create_and_lists_each_update() -> None:
    sheet_revs = [
        {
            "sheet": "Tổng quan",
            "row": 4,
            "version": "V0.1",
            "date": "2026-12-10",
            "author": "Quang Minh Nguyễn",
            "description": "Khởi tạo bảng member",
        },
        {
            "sheet": "Tổng quan",
            "row": 5,
            "version": "V0.2",
            "date": "2026-12-10",
            "author": "Quang Minh Nguyễn",
            "description": "Thêm trường decision_date",
        },
    ]

    created = fetch_sheet.build_revision_entries_from_sheet(
        mode="create",
        operation_date="10/12/2026",
        sheet_revisions=sheet_revs,
    )
    assert len(created) == 2
    assert created[0]["change_location"] == "Tạo mới"
    assert created[0]["change_type"] == "A"
    assert created[0]["old_version"] == "N/A"
    assert created[0]["new_version"] == "V0.1"
    assert created[1]["change_location"] == "Chỉnh sửa"
    assert created[1]["change_type"] == "M"
    assert created[1]["old_version"] == "V0.1"
    assert created[1]["new_version"] == "V0.2"
    assert created[1]["change_desc"] == "- Thêm trường decision_date"
    assert created[1]["change_source"] == "Quang Minh Nguyễn"

    created_empty = fetch_sheet.build_revision_entries_from_sheet(
        mode="create",
        operation_date="10/12/2026",
        sheet_revisions=[],
    )
    assert len(created_empty) == 1
    assert created_empty[0]["change_desc"] == "Tạo mới"
    assert created_empty[0]["new_version"] == "N/A"

    prev_docx = [created[0]]
    sheet_revs_v3 = [
        *sheet_revs,
        {
            "sheet": "Tổng quan",
            "row": 6,
            "version": "V0.3",
            "date": "2026-12-11",
            "author": "Quang Minh Nguyễn",
            "description": "Cập nhật độ dài name",
        },
    ]
    updated = fetch_sheet.build_revision_entries_from_sheet(
        mode="update",
        operation_date="11/12/2026",
        sheet_revisions=sheet_revs_v3,
        prev_docx_revisions=prev_docx,
    )
    assert len(updated) == 3
    assert updated[0] == created[0]
    assert updated[1]["old_version"] == "V0.1"
    assert updated[1]["new_version"] == "V0.2"
    assert updated[2]["old_version"] == "V0.2"
    assert updated[2]["new_version"] == "V0.3"
    assert updated[2]["change_desc"] == "- Cập nhật độ dài name"

    fallback = fetch_sheet.build_revision_entries_from_sheet(
        mode="update",
        operation_date="12/12/2026",
        sheet_revisions=[sheet_revs[0]],
        prev_docx_revisions=prev_docx,
        fallback_changes=["Bảng member thêm trường status"],
    )
    assert len(fallback) == 2
    assert fallback[1]["old_version"] == "V0.1"
    assert fallback[1]["new_version"] == "N/A"
    assert fallback[1]["change_desc"] == "- Bảng member thêm trường status"
