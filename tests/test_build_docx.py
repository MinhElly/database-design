"""Synthetic DOCX template inspection, population, formatting preservation, and Document QA tests.

All test templates are synthesized programmatically in temporary directories so no
confidential internal templates or generated binary documents are committed to Git.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from scripts import build_docx, ir_utils

REPRESENTATIVE_IR_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "representative_design_ir.json"
)


def _add_bookmark_around(
    doc: Document,
    first_el: Any,
    last_el: Any,
    *,
    bm_id: str,
    bm_name: str,
) -> None:
    bm_start = OxmlElement("w:bookmarkStart")
    bm_start.set(qn("w:id"), bm_id)
    bm_start.set(qn("w:name"), bm_name)
    bm_end = OxmlElement("w:bookmarkEnd")
    bm_end.set(qn("w:id"), bm_id)
    first_el.addprevious(bm_start)
    last_el.addnext(bm_end)


def _build_synthetic_template(path: Path) -> Path:
    """Create a synthetic DOCX template with headers, footers, merges, and a repeating block."""
    doc = Document()

    # Configure explicit section geometry, margins, headers & footers
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(20)
    sec.bottom_margin = Mm(22)
    sec.left_margin = Mm(25)
    sec.right_margin = Mm(20)
    sec.different_first_page_header_footer = True
    sec.header.paragraphs[0].text = "Synthetic Internal Header — Confidential"
    sec.footer.paragraphs[0].text = "Synthetic Footer"
    sec.first_page_footer.paragraphs[0].text = "Cover Page Footer"

    # Cover paragraphs (with bold run + tab + embedded page break inside same paragraph!)
    p_title = doc.add_paragraph()
    p_title.style = doc.styles["Title"]
    r_title = p_title.add_run("{{system_name}}")
    r_title.bold = True
    r_title.font.size = Pt(18)

    p_meta = doc.add_paragraph()
    p_meta.add_run("Mã tài liệu:\t")
    r_code = p_meta.add_run("{{doc_code}}")
    r_code.italic = True

    # Multi-run paragraph containing a token AND a page break inside the same run/paragraph
    p_year_break = doc.add_paragraph()
    r_year = p_year_break.add_run("Năm {{year}}")
    r_year.add_break(WD_BREAK.PAGE)
    p_year_break.add_run("TỔNG QUAN")

    # Section 1: ERD location (Phase 3 pending placeholder)
    doc.add_heading("1. Mô hình quan hệ dữ liệu (ERD)", level=1)
    doc.add_paragraph("Hình 1: {{erd_image}}")

    # Section 2: Table catalog with merged banner row + Table Grid style + repeating header
    doc.add_heading("2. Danh mục bảng dữ liệu", level=1)
    tbl_cat = doc.add_table(rows=3, cols=3)
    tbl_cat.style = "Table Grid"
    # Merged banner on row 0
    tbl_cat.cell(0, 0).merge(tbl_cat.cell(0, 2))
    tbl_cat.cell(0, 0).text = "Tổng hợp bảng"
    # Header row 1 with w:tblHeader
    tr_pr = tbl_cat.rows[1]._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))
    for idx, label in enumerate(("STT", "Tên bảng", "Mô tả")):
        tbl_cat.cell(1, idx).text = label
    # Prototype data row 2
    tbl_cat.cell(2, 0).text = ""
    tbl_cat.cell(2, 1).text = "{{table_name}}"
    tbl_cat.cell(2, 2).text = "{{table_desc}}"

    # Section 3: Repeating per-table definition block (wrapped in a bookmark)
    doc.add_heading("3. Chi tiết các bảng", level=1)
    p_tbl_hdr = doc.add_heading("Bảng {{table_name}} — {{table_desc}}", level=2)

    tbl_cols = doc.add_table(rows=2, cols=7)
    tbl_cols.style = "Table Grid"
    for idx, label in enumerate(
        ("STT", "Tên cột", "Kiểu dữ liệu", "Nullable", "Key", "Mặc định", "Mô tả")
    ):
        tbl_cols.cell(0, idx).text = label
    for idx, tok in enumerate(
        ("", "{{col_name}}", "{{col_type}}", "{{col_null}}", "{{col_key}}", "{{col_def}}", "")
    ):
        tbl_cols.cell(1, idx).text = tok

    p_pk = doc.add_paragraph("Khóa chính (PK): {{pk_info}}")
    p_fk = doc.add_paragraph("Khóa ngoại (FK): {{fk_info}}")
    p_chk = doc.add_paragraph("Ràng buộc khác (UQ/CHECK): {{other_constraints}}")

    tbl_idx = doc.add_table(rows=2, cols=3)
    tbl_idx.style = "Table Grid"
    for idx, label in enumerate(("STT", "Tên Index", "Chi tiết & Lý do")):
        tbl_idx.cell(0, idx).text = label
    tbl_idx.cell(1, 1).text = "{{idx_name}}"
    tbl_idx.cell(1, 2).text = "{{idx_detail}}"

    p_part = doc.add_paragraph("Phân vùng vật lý: {{partition_info}}")
    p_norm = doc.add_paragraph("Phụ thuộc hàm / Ngoại lệ 3NF: {{norm_info}}")

    _add_bookmark_around(
        doc,
        p_tbl_hdr._p,
        p_norm._p,
        bm_id="10",
        bm_name="SYNTH_TABLE_BLOCK",
    )

    # Trailing section for findings/assumptions (no placeholders — uses set_paragraph_text)
    doc.add_heading("4. Ghi chú & Vấn đề chờ xác nhận", level=1)
    doc.add_paragraph("Ghi chú mẫu sẽ được thay thế bằng danh sách vấn đề.")

    # Add simple TOC field to test field detection & updateFields setting
    p_toc = doc.add_paragraph()
    r_begin = p_toc.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)
    r_instr = p_toc.add_run()
    instr = OxmlElement("w:instrText")
    instr.text = 'TOC \\o "1-3" \\h \\z \\u'
    r_instr._r.append(instr)
    r_end = p_toc.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)

    # Suppress unused variable warnings
    assert p_pk is not None and p_fk is not None and p_chk is not None and p_part is not None

    doc.save(str(path))
    return path


def _build_mapping_for_synthetic_template(
    inspection: dict[str, Any],
    *,
    use_bookmark: bool = False,
    unresolved_mappings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    bm = inspection["bookmarks"][0]
    block_spec: dict[str, Any] = (
        {"bookmark": bm["name"]}
        if use_bookmark
        else {
            "start_body_index": bm["start_body_index"],
            "end_body_index": bm["end_body_index"],
        }
    )

    # Find paragraph refs by inspection content (simulating AI semantic mapping)
    by_text = {
        el["text"]: el["ref"]
        for el in inspection["elements"]
        if el["kind"] == "paragraph"
    }
    p_findings = by_text["Ghi chú mẫu sẽ được thay thế bằng danh sách vấn đề."]

    return {
        "mapping_version": "1.0.0",
        "template_content_sha256": inspection["source"]["content_sha256"],
        "erd_policy": {
            "required": True,
            "status": "pending",
            "reason": "ERD rendering deferred to Phase 4",
        },
        "operations": [
            {
                "id": "cover-system-name",
                "op": "replace_paragraph_token",
                "target": by_text["{{system_name}}"],
                "token": "{{system_name}}",
                "source": "metadata.system_name",
                "required": True,
            },
            {
                "id": "cover-doc-code",
                "op": "replace_paragraph_token",
                "target": by_text["Mã tài liệu:\t{{doc_code}}"],
                "token": "{{doc_code}}",
                "source": "metadata.doc_code",
                "required": False,
                "default_if_missing": "TBD",
            },
            {
                "id": "cover-year",
                "op": "replace_paragraph_token",
                "target": by_text["Năm {{year}}TỔNG QUAN"],
                "token": "{{year}}",
                "source": "metadata.year",
                "required": False,
                "default_if_missing": "",
            },
            {
                "id": "erd-placeholder",
                "op": "mark_erd_pending",
                "target": by_text["Hình 1: {{erd_image}}"],
                "token": "{{erd_image}}",
                "text": "[ERD chờ sinh ở Phase 4]",
                "required": True,
            },
            {
                "id": "table-catalog",
                "op": "populate_table_rows",
                "target": "tbl:0",
                "source": "tables",
                "template_row_index": 2,
                "required": True,
                "columns": [
                    {"col_index": 0, "source": "$index1"},
                    {"col_index": 1, "source": "name"},
                    {"col_index": 2, "source": "description", "default_if_missing": ""},
                ],
            },
            {
                "id": "table-detail-blocks",
                "op": "repeat_block",
                "source": "tables",
                "block": block_spec,
                "required": True,
                "item_operations": [
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:0",
                        "replacements": [
                            {"token": "{{table_name}}", "source": "name"},
                            {
                                "token": "{{table_desc}}",
                                "source": "description",
                                "default_if_missing": "",
                            },
                        ],
                    },
                    {
                        "op": "populate_table_rows",
                        "relative_ref": "tbl:0",
                        "source": "columns",
                        "template_row_index": 1,
                        "columns": [
                            {"col_index": 0, "source": "$index1"},
                            {"col_index": 1, "source": "name"},
                            {"col_index": 2, "source": "data_type"},
                            {"col_index": 3, "source": "$derived.nullable_flag"},
                            {"col_index": 4, "source": "$derived.key_flag"},
                            {"col_index": 5, "source": "default", "default_if_missing": ""},
                            {
                                "col_index": 6,
                                "source": "$derived.column_description_with_notes",
                            },
                        ],
                    },
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:1",
                        "token": "{{pk_info}}",
                        "source": "$derived.primary_key_summary",
                    },
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:2",
                        "token": "{{fk_info}}",
                        "source": "$derived.foreign_keys_summary",
                        "default_if_missing": "Không có",
                    },
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:3",
                        "token": "{{other_constraints}}",
                        "source": "$derived.all_constraints_summary",
                    },
                    {
                        "op": "populate_table_rows",
                        "relative_ref": "tbl:1",
                        "source": "indexes",
                        "template_row_index": 1,
                        "empty_row_values": {"0": "", "1": "Không có", "2": ""},
                        "columns": [
                            {"col_index": 0, "source": "$index1"},
                            {"col_index": 1, "source": "name"},
                            {"col_index": 2, "source": "$derived.index_detail"},
                        ],
                    },
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:4",
                        "token": "{{partition_info}}",
                        "source": "$derived.partition_summary",
                        "default_if_missing": "Không phân vùng",
                    },
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:5",
                        "token": "{{norm_info}}",
                        "source": "$derived.denormalization_summary",
                        "default_if_missing": "",
                    },
                ],
            },
            {
                "id": "findings-section",
                "op": "set_paragraph_text",
                "target": p_findings,
                "source": "$derived.findings_summary",
                "required": False,
                "default_if_missing": "Không có vấn đề tồn đọng.",
            },
        ],
        "unresolved_mappings": unresolved_mappings or [],
    }


def test_missing_and_invalid_templates_fail_clearly(tmp_path: Path) -> None:
    with pytest.raises(build_docx.DocxBuildError, match="not found"):
        build_docx.inspect_template(tmp_path / "missing.docx")

    txt_file = tmp_path / "wrong.txt"
    txt_file.write_text("not a docx", encoding="utf-8")
    with pytest.raises(build_docx.DocxBuildError, match="Unsupported template format"):
        build_docx.inspect_template(txt_file)

    corrupt_docx = tmp_path / "corrupt.docx"
    corrupt_docx.write_bytes(b"corrupt zip bytes")
    with pytest.raises(build_docx.DocxBuildError, match="not a valid DOCX"):
        build_docx.inspect_template(corrupt_docx)


def test_rejects_invalid_ir_stale_mapping_and_template_overwrite(tmp_path: Path) -> None:
    tpl = _build_synthetic_template(tmp_path / "tpl.docx")
    inspection = build_docx.inspect_template(tpl)
    valid_ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    mapping = _build_mapping_for_synthetic_template(inspection)

    # Reject overwriting original template
    with pytest.raises(build_docx.DocxBuildError, match="Refusing to overwrite"):
        build_docx.build_docx(valid_ir, tpl, mapping, tpl)

    # Reject invalid Design IR
    bad_ir = {"ir_version": "1.1.0", "metadata": {"system_name": "Bad", "version": "1.0"}}
    with pytest.raises(build_docx.DocxBuildError, match="failed design-stage QA"):
        build_docx.build_docx(bad_ir, tpl, mapping, tmp_path / "out.docx")

    # Reject stale mapping (mismatched SHA-256)
    stale_mapping = copy.deepcopy(mapping)
    stale_mapping["template_content_sha256"] = "0" * 64
    with pytest.raises(build_docx.DocxBuildError, match="template_content_sha256 does not match"):
        build_docx.build_docx(valid_ir, tpl, stale_mapping, tmp_path / "out.docx")

    # Reject unsupported operation
    bad_op_mapping = copy.deepcopy(mapping)
    bad_op_mapping["operations"].append({"op": "magic_ai_rewrite", "target": "p:0"})
    with pytest.raises(build_docx.DocxBuildError, match="Unsupported operation"):
        build_docx.build_docx(valid_ir, tpl, bad_op_mapping, tmp_path / "out.docx")


def test_end_to_end_build_with_representative_ir_preserves_formatting_and_draft_status(
    tmp_path: Path,
) -> None:
    tpl = _build_synthetic_template(tmp_path / "tpl.docx")
    tpl_sha_before = build_docx.compute_file_sha256(tpl)
    inspection = build_docx.inspect_template(tpl)

    ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    # Add a physical partition + composite FK on an extra table to test all required IR elements
    ir["tables"][1]["partition"] = {
        "strategy": "range",
        "key_columns": ["order_date"],
        "granularity": "monthly",
        "retention": "7 years",
        "reason": "Time-range archival and monthly pruning",
        "status": "pending_confirmation",
    }

    mapping = _build_mapping_for_synthetic_template(inspection, use_bookmark=True)
    out_docx = tmp_path / "TKCSDL_draft.docx"

    report = build_docx.build_docx(ir, tpl, mapping, out_docx)

    # Original template must be completely untouched
    assert build_docx.compute_file_sha256(tpl) == tpl_sha_before
    assert report.template_sha256_before == tpl_sha_before
    assert report.template_sha256_after == tpl_sha_before

    # Passed deterministic QA, but classified as Draft due to pending ERD & unknown DBMS
    assert report.passed
    assert report.document_status == "draft"
    warning_codes = {w.code for w in report.warnings}
    assert "DOCX-ERD-PENDING" in warning_codes
    assert "DOCX-DBMS-UNKNOWN" in warning_codes
    assert report.repeated_block_counts["table-catalog"] == 3
    assert report.repeated_block_counts["table-detail-blocks"] == 3
    assert any("visual_layout_rendering" in item for item in report.not_checked)
    assert any("word_pagination_and_toc" in item for item in report.not_checked)

    # Re-open output DOCX and inspect content, Unicode, formatting, merges, headers & breaks
    out_doc = Document(str(out_docx))
    full_text = "\n".join(
        [p.text for p in out_doc.paragraphs]
        + [c.text for t in out_doc.tables for r in t.rows for c in r.cells]
    )

    # Vietnamese / Unicode & metadata
    assert "Hệ thống Quản lý Đơn hàng (Sanitized)" in full_text
    assert "TKCSDL-DEMO-001" in full_text
    assert "[ERD chờ sinh ở Phase 4]" in full_text

    # Composite PK, FK, CHECK constraint, index with rationale, partition, denormalization exception
    assert "Khóa chính (PK): order_id, line_no" in full_text
    assert "customer_id -> customers.customer_id" in full_text
    assert "pk_order_items" not in full_text
    assert "fk_orders_customers" not in full_text
    quantity_rule = next(
        chk["description"] for table in ir["tables"]
        for chk in (table.get("constraints") or {}).get("check_constraints", [])
        if chk.get("name") == "chk_order_items_quantity"
    )
    assert quantity_rule in full_text
    assert "CHECK (" not in full_text and "UNIQUE (" not in full_text
    assert "idx_orders_customer_id" in full_text
    expected_part = "Strategy: range; Keys: order_date; Granularity: monthly; Retention: 7 years"
    assert expected_part in full_text
    assert "Point-in-time historical transaction price" in full_text

    # Formatting preservation: bold title, tab in doc_code, page break preserved in year paragraph!
    assert out_doc.paragraphs[0].style.name == "Title"
    assert out_doc.paragraphs[0].runs[0].bold is True
    assert "\t" in out_doc.paragraphs[1].text
    assert out_doc.paragraphs[2]._p.find(f".//{qn('w:br')}") is not None
    assert "2026" in out_doc.paragraphs[2].text

    # Section geometry, headers & footers preserved
    sec = out_doc.sections[0]
    assert sec.different_first_page_header_footer is True
    assert sec.header.paragraphs[0].text == "Synthetic Internal Header — Confidential"
    assert sec.footer.paragraphs[0].text == "Synthetic Footer"
    assert sec.first_page_footer.paragraphs[0].text == "Cover Page Footer"

    # Merged banner row, Table Grid style, and w:tblHeader preserved on table catalog
    cat_tbl = out_doc.tables[0]
    assert cat_tbl.style.name == "Table Grid"
    assert len(cat_tbl.rows) == 5  # merged banner + header + 3 tables
    assert cat_tbl.cell(0, 0).text == "Tổng hợp bảng"
    assert cat_tbl.rows[1]._tr.find(f"{qn('w:trPr')}/{qn('w:tblHeader')}") is not None

    # No duplicate bookmark IDs in cloned repeating blocks
    bm_starts = list(out_doc.element.body.iter(qn("w:bookmarkStart")))
    bm_ids = [b.get(qn("w:id")) for b in bm_starts]
    assert len(bm_ids) == len(set(bm_ids))

    # Word updateFields enabled because template contained TOC field
    assert out_doc.settings.element.find(qn("w:updateFields")) is not None


def test_optional_missing_values_and_unresolved_required_mappings(tmp_path: Path) -> None:
    tpl = _build_synthetic_template(tmp_path / "tpl.docx")
    inspection = build_docx.inspect_template(tpl)

    # Remove optional doc_code & year to test missing optional value handling
    ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    ir["metadata"].pop("doc_code", None)
    ir["metadata"].pop("year", None)

    mapping = _build_mapping_for_synthetic_template(
        inspection,
        unresolved_mappings=[
            {
                "ir_path": "tables[*].partition",
                "required": True,
                "reason": "Template lacks a dedicated partition table.",
            }
        ],
    )
    out_docx = tmp_path / "unresolved.docx"
    report = build_docx.build_docx(ir, tpl, mapping, out_docx)

    assert not report.passed
    assert report.document_status == "draft"
    assert "DOCX-UNRESOLVED-REQUIRED" in {e.code for e in report.errors}

    out_doc = Document(str(out_docx))
    assert "TBD" in out_doc.paragraphs[1].text


def test_verify_docx_detects_missing_ir_table_or_column(tmp_path: Path) -> None:
    tpl = _build_synthetic_template(tmp_path / "tpl.docx")
    inspection = build_docx.inspect_template(tpl)
    ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    mapping = _build_mapping_for_synthetic_template(inspection)
    out_docx = tmp_path / "partial.docx"

    build_docx.build_docx(ir, tpl, mapping, out_docx)

    # Verify against an IR with an extra table/column that was NOT rendered into out_docx
    extended_ir = copy.deepcopy(ir)
    extended_ir["tables"].append(
        {
            "name": "unrendered_audit_log",
            "columns": [{"name": "audit_secret_col", "data_type": "BIGINT", "is_pk": True}],
        }
    )
    qa_report = build_docx.verify_docx(tpl, extended_ir, mapping, out_docx)
    assert not qa_report.passed
    codes = {e.code for e in qa_report.errors}
    assert "DOCX-MISSING-TABLE" in codes
    assert "DOCX-MISSING-COLUMN" in codes


def test_cli_inspect_build_and_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tpl = _build_synthetic_template(tmp_path / "cli_tpl.docx")
    insp_path = tmp_path / "inspection.json"
    map_path = tmp_path / "mapping.json"
    out_docx = tmp_path / "cli_out.docx"
    rep_path = tmp_path / "report.json"

    # 1. inspect
    monkeypatch.setattr(
        "sys.argv",
        ["build_docx.py", "inspect", "--template", str(tpl), "--output", str(insp_path)],
    )
    build_docx.main()
    inspection = json.loads(insp_path.read_text(encoding="utf-8"))
    assert inspection["template_inspection_version"] == "1.0.0"

    # 2. build
    mapping = _build_mapping_for_synthetic_template(inspection)
    map_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_docx.py",
            "build",
            "--template",
            str(tpl),
            "--ir",
            str(REPRESENTATIVE_IR_PATH),
            "--mapping",
            str(map_path),
            "--output",
            str(out_docx),
            "--report",
            str(rep_path),
        ],
    )
    build_docx.main()
    report_data = json.loads(rep_path.read_text(encoding="utf-8"))
    assert report_data["passed"] is True
    assert report_data["document_status"] == "draft"

    # 3. verify
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_docx.py",
            "verify",
            "--template",
            str(tpl),
            "--ir",
            str(REPRESENTATIVE_IR_PATH),
            "--mapping",
            str(map_path),
            "--docx",
            str(out_docx),
            "--json",
        ],
    )
    build_docx.main()


def test_row_index_strips_ooxml_auto_numbering_across_cloned_tables(tmp_path: Path) -> None:
    """Templates using `<w:numPr>` on TT/STT cells must restart per table without double numbers."""
    tpl = _build_synthetic_template(tmp_path / "tpl_numpr.docx")
    # Inject `<w:numPr>` into the prototype column row cell 0 of the 7-column repeating table
    doc = Document(str(tpl))
    proto_tbl = next(t for t in doc.tables if len(t.rows[0].cells) == 7)
    p = proto_tbl.rows[1].cells[0].paragraphs[0]._p
    ppr = p.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p.insert(0, ppr)
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id = OxmlElement("w:numId")
    num_id.set(qn("w:val"), "2")
    num_pr.append(ilvl)
    num_pr.append(num_id)
    ppr.append(num_pr)
    doc.save(str(tpl))

    inspection = build_docx.inspect_template(tpl)
    ir = ir_utils.load_json(REPRESENTATIVE_IR_PATH)
    mapping = _build_mapping_for_synthetic_template(inspection, use_bookmark=True)
    out_docx = tmp_path / "out_numpr.docx"
    report = build_docx.build_docx(ir, tpl, mapping, out_docx)
    assert report.passed

    out_doc = Document(str(out_docx))
    # Every repeating table's data rows should restart at "1" with `<w:numPr>` removed
    detail_tables = [
        t
        for t in out_doc.tables
        if len(t.rows[0].cells) == 7 and t.rows[0].cells[1].text.strip() == "Tên cột"
    ]
    assert len(detail_tables) == 3
    for tbl in detail_tables:
        for idx, row in enumerate(tbl.rows[1:], start=1):
            assert row.cells[0].text.strip() == str(idx)
            assert row.cells[0]._tc.find(f".//{qn('w:numPr')}") is None
            ind = row.cells[0]._tc.find(f".//{qn('w:ind')}")
            assert ind is not None
            assert ind.get(qn("w:firstLine")) == "0"

