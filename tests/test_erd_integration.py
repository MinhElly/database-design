"""Deterministic unit tests for ERD fingerprinting, coverage QA, Artifact QA, and DOCX embedding.

Note: These tests exercise Python structural QA, PNG Artifact QA, reuse logic, and
DOCX image embedding deterministically using synthetic PNGs in temporary directories.
Real `diagram-design` HTML/SVG + Playwright PNG generation and visual review are
performed separately in the external integration smoke test (never conflated here).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm
from PIL import Image

from scripts import build_docx, ir_utils, qa_check


def _make_png(path: Path, width: int, height: int, color: tuple[int, int, int]) -> Path:
    """Create a valid non-blank synthetic PNG solely for deterministic unit tests."""
    img = Image.new("RGB", (width, height), color=color)
    img.save(path, format="PNG")
    return path


def _multi_module_ir() -> dict[str, Any]:
    """Build a sanitized multi-module IR with cross-module FK and composite PK/FK."""
    return {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "target_dbms_version": "16",
        "metadata": {"system_name": "Sanitized Multi-Module OMS", "version": "1.0"},
        "modules": [
            {"name": "crm", "description": "Customer management", "source": "sheet"},
            {"name": "sales", "description": "Orders and shipments", "source": "sheet"},
        ],
        "tables": [
            {
                "schema": "crm",
                "name": "customers",
                "module": "crm",
                "description": "Customer master",
                "columns": [
                    {"name": "tenant_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "customer_id",
                        "data_type": "BIGINT",
                        "is_pk": True,
                        "nullable": False,
                    },
                    {"name": "full_name", "data_type": "VARCHAR(200)", "nullable": False},
                ],
                "constraints": {
                    "primary_key": {
                        "name": "pk_customers",
                        "columns": ["tenant_id", "customer_id"],
                    }
                },
                "indexes": [],
            },
            {
                "schema": "sales",
                "name": "orders",
                "module": "sales",
                "description": "Sales orders",
                "columns": [
                    {"name": "order_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "tenant_id", "data_type": "BIGINT", "is_fk": True, "nullable": False},
                    {
                        "name": "customer_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "nullable": False,
                    },
                    {"name": "amount", "data_type": "NUMERIC(18,2)", "nullable": False},
                ],
                "constraints": {
                    "primary_key": {"name": "pk_orders", "columns": ["order_id"]},
                    "foreign_keys": [
                        {
                            "name": "fk_orders_customers",
                            "columns": ["tenant_id", "customer_id"],
                            "ref_schema": "crm",
                            "ref_table": "customers",
                            "ref_columns": ["tenant_id", "customer_id"],
                            "on_delete": "RESTRICT",
                        }
                    ],
                    "check_constraints": [
                        {
                            "name": "chk_orders_amount",
                            "columns": ["amount"],
                            "expression": "amount >= 0",
                            "description": "Số tiền không được âm.",
                        }
                    ],
                },
                "indexes": [
                    {
                        "name": "idx_orders_customer",
                        "columns": ["tenant_id", "customer_id"],
                        "reason": "Supports composite FK lookups",
                    }
                ],
                "partition": {
                    "strategy": "hash",
                    "key_columns": ["tenant_id"],
                    "reason": "Tenant isolation for large order volumes",
                },
            },
        ],
        "erd_diagrams": [
            {
                "id": "ERD-00",
                "level": 1,
                "diagram_type": "er",
                "title": "System Overview",
                "tables": ["crm.customers", "sales.orders"],
                "stub_tables": [],
            },
            {
                "id": "ERD-01",
                "level": 2,
                "diagram_type": "db-schema",
                "module": "crm",
                "title": "CRM Module ERD",
                "tables": ["crm.customers"],
                "stub_tables": [],
            },
            {
                "id": "ERD-02",
                "level": 2,
                "diagram_type": "db-schema",
                "module": "sales",
                "title": "Sales Module ERD",
                "tables": ["sales.orders"],
                "stub_tables": ["crm.customers"],
            },
        ],
        "findings": [],
    }


def _build_template_with_cover_art_and_erd_block(path: Path, cover_png: Path) -> Path:
    """Create a synthetic DOCX template with existing cover artwork and a repeating ERD block."""
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(20)
    sec.bottom_margin = Mm(20)
    sec.left_margin = Mm(25)
    sec.right_margin = Mm(20)

    # Cover artwork (must be preserved untouched, and must NOT falsely satisfy ERD checks!)
    p_logo = doc.add_paragraph()
    p_logo.add_run().add_picture(str(cover_png), width=Inches(1.5))

    doc.add_heading("{{system_name}}", level=1)

    # Repeating ERD block (prototype paragraphs)
    p_erd_title = doc.add_heading("{{erd_title}}", level=2)
    p_erd_img = doc.add_paragraph("{{erd_image}}")
    bm_start = OxmlElement("w:bookmarkStart")
    bm_start.set(qn("w:id"), "1")
    bm_start.set(qn("w:name"), "ERD_PROTO")
    bm_end = OxmlElement("w:bookmarkEnd")
    bm_end.set(qn("w:id"), "1")
    p_erd_title._p.addprevious(bm_start)
    p_erd_img._p.addnext(bm_end)

    # Single summary table block for repeating DB tables
    p_tbl_hdr = doc.add_heading("Table {{table_name}}", level=2)
    tbl = doc.add_table(rows=2, cols=3)
    tbl.cell(0, 0).text = "Column"
    tbl.cell(0, 1).text = "Type"
    tbl.cell(0, 2).text = "Key"
    p_constraints = doc.add_paragraph("Constraints: {{constraints}}")
    p_indexes = doc.add_paragraph("Indexes: {{indexes}}")
    p_partition = doc.add_paragraph("Partition: {{partition}}")
    bm2_start = OxmlElement("w:bookmarkStart")
    bm2_start.set(qn("w:id"), "2")
    bm2_start.set(qn("w:name"), "TBL_PROTO")
    bm2_end = OxmlElement("w:bookmarkEnd")
    bm2_end.set(qn("w:id"), "2")
    p_tbl_hdr._p.addprevious(bm2_start)
    p_partition._p.addnext(bm2_end)

    assert tbl is not None and p_constraints is not None and p_indexes is not None
    doc.save(str(path))
    return path


def test_legacy_erd_design_coverage_and_single_overall_delivery() -> None:
    # Legacy baselines can be inspected, but cannot be delivered as multiple diagrams.
    ir = _multi_module_ir()
    report = qa_check.evaluate_qa(ir, stage="design")
    assert report.passed
    assert report.errors == []
    assert report.warnings == []

    legacy_delivery = qa_check.evaluate_qa(ir, stage="delivery")
    assert "QA-ERD-COUNT" in {e.code for e in legacy_delivery.errors}
    overall_ir = copy.deepcopy(ir)
    overall_ir["erd_diagrams"] = [overall_ir["erd_diagrams"][0]]
    overall_ir["erd_diagrams"][0]["diagram_type"] = "db-schema"
    assert qa_check.evaluate_qa(overall_ir, stage="delivery").passed

    # Full table coverage is required even for an overall diagram.
    overall_ir["erd_diagrams"][0]["tables"] = ["sales.orders"]
    incomplete = qa_check.evaluate_qa(overall_ir, stage="delivery")
    assert {"QA-ERD-COVERAGE", "QA-ERD-FK-COVERAGE"} <= {e.code for e in incomplete.errors}

    # Missing cross-module stub causes QA-ERD-FK-COVERAGE error!
    missing_stub_ir = copy.deepcopy(ir)
    missing_stub_ir["erd_diagrams"][2]["stub_tables"] = []
    rep_fk = qa_check.evaluate_qa(missing_stub_ir, stage="delivery")
    assert not rep_fk.passed
    assert "QA-ERD-FK-COVERAGE" in {e.code for e in rep_fk.errors}

    # Missing full table coverage (table only listed as stub, never full) causes QA-ERD-COVERAGE!
    stub_only_ir = copy.deepcopy(ir)
    stub_only_ir["erd_diagrams"] = [stub_only_ir["erd_diagrams"][2]]
    rep_cov = qa_check.evaluate_qa(stub_only_ir, stage="delivery")
    assert not rep_cov.passed
    assert "QA-ERD-COVERAGE" in {e.code for e in rep_cov.errors}

    # Invalid stub ref and overlap between full table and stub fail QA
    bad_stub_ir = copy.deepcopy(ir)
    bad_stub_ir["erd_diagrams"][2]["stub_tables"] = ["crm.customers", "sales.orders", "ghost.tbl"]
    rep_bad = qa_check.evaluate_qa(bad_stub_ir, stage="delivery")
    assert not rep_bad.passed
    err_codes = {e.code for e in rep_bad.errors}
    assert "QA-ERD-STUB" in err_codes
    assert "QA-ERD-STUB-OVERLAP" in err_codes


def test_erd_fingerprint_sensitivity_and_artifact_reuse(tmp_path: Path) -> None:
    ir = _multi_module_ir()
    erd = ir["erd_diagrams"][2]

    fp_base = ir_utils.compute_erd_fingerprint(
        ir,
        erd,
        brand_profile={"accent": "#bf4520"},
        layout_config={"font_source": "system", "scale": 2},
        renderer_version="diagram-design@2.6",
    )
    # Deterministic on identical inputs
    assert (
        ir_utils.compute_erd_fingerprint(
            ir,
            erd,
            brand_profile={"accent": "#bf4520"},
            layout_config={"scale": 2, "font_source": "system"},
            renderer_version="diagram-design@2.6",
        )
        == fp_base
    )

    # Changes when brand, layout, renderer version, or IR columns change
    assert (
        ir_utils.compute_erd_fingerprint(
            ir,
            erd,
            brand_profile={"accent": "#1e3a8a"},
            layout_config={"font_source": "system", "scale": 2},
            renderer_version="diagram-design@2.6",
        )
        != fp_base
    )
    assert (
        ir_utils.compute_erd_fingerprint(
            ir,
            erd,
            brand_profile={"accent": "#bf4520"},
            layout_config={"font_source": "system", "scale": 3},
            renderer_version="diagram-design@2.6",
        )
        != fp_base
    )
    assert (
        ir_utils.compute_erd_fingerprint(
            ir,
            erd,
            brand_profile={"accent": "#bf4520"},
            layout_config={"font_source": "system", "scale": 2},
            renderer_version="diagram-design@2.7",
        )
        != fp_base
    )

    # Reuse check: valid PNG + matching hash -> reusable
    html_file = tmp_path / "erd_sales.html"
    html_file.write_text("<html><svg></svg></html>", encoding="utf-8")
    png_file = _make_png(tmp_path / "erd_sales.png", 900, 500, (245, 245, 245))
    erd["content_hash"] = fp_base
    erd["spec_path"] = str(html_file)
    erd["image_path"] = str(png_file)

    ok, reason = ir_utils.can_reuse_erd_artifact(erd, fp_base, workspace_root=tmp_path)
    assert ok and reason == "reusable"

    # Stale hash -> not reusable
    ok_stale, reason_stale = ir_utils.can_reuse_erd_artifact(erd, "0" * 64, workspace_root=tmp_path)
    assert not ok_stale and reason_stale == "content_hash_mismatch"

    # Corrupted PNG -> not reusable
    png_file.write_bytes(b"corrupted bytes")
    ok_bad, reason_bad = ir_utils.can_reuse_erd_artifact(erd, fp_base, workspace_root=tmp_path)
    assert not ok_bad and reason_bad.startswith("invalid_png")


def test_erd_artifact_qa_detects_missing_corrupt_stale_and_unsafe_paths(tmp_path: Path) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    outside = tmp_path / "outside.png"
    _make_png(outside, 800, 400, (200, 200, 200))

    valid_png = _make_png(workspace / "ok.png", 960, 540, (240, 240, 240))
    corrupt_png = workspace / "corrupt.png"
    corrupt_png.write_bytes(b"not a png")
    jpg_as_png = workspace / "wrong_fmt.png"
    Image.new("RGB", (600, 400), color=(220, 220, 220)).save(jpg_as_png, format="JPEG")

    ir = _multi_module_ir()
    ir["erd_diagrams"][0]["image_path"] = str(valid_png)
    ir["erd_diagrams"][0]["content_hash"] = "stale-hash"
    ir["erd_diagrams"][1]["image_path"] = str(corrupt_png)
    ir["erd_diagrams"][2]["image_path"] = str(outside)

    report = qa_check.evaluate_erd_artifacts(
        ir,
        workspace_root=workspace,
        expected_fingerprints={"ERD-00": "fresh-hash"},
    )
    assert not report.passed
    codes = {e.code for e in report.errors}
    assert "QA-ERD-STALE" in codes
    assert "QA-ERD-PNG-CORRUPT" in codes
    assert "QA-ERD-PATH-UNSAFE" in codes
    assert any("erd_semantic_and_visual_fidelity" in item for item in report.not_checked)

    # Wrong format (JPEG saved with .png extension) + missing image
    ir2 = _multi_module_ir()
    ir2["erd_diagrams"][0]["image_path"] = str(jpg_as_png)
    ir2["erd_diagrams"][1]["image_path"] = str(workspace / "missing.png")
    ir2["erd_diagrams"][2].pop("image_path", None)
    rep2 = qa_check.evaluate_erd_artifacts(ir2, workspace_root=workspace)
    codes2 = {e.code for e in rep2.errors}
    assert "QA-ERD-PNG-FORMAT" in codes2
    assert "QA-ERD-PNG-MISSING" in codes2


def test_single_erd_embedding_aspect_ratio_cover_preservation_and_ready_gate(
    tmp_path: Path,
) -> None:
    cover_png = _make_png(tmp_path / "cover_logo.png", 300, 120, (30, 58, 138))
    tpl = _build_template_with_cover_art_and_erd_block(tmp_path / "tpl.docx", cover_png)
    inspection = build_docx.inspect_template(tpl)

    # One overall figure, containing both modules, embedded once.
    erd0_png = _make_png(tmp_path / "erd0.png", 2400, 1200, (245, 245, 245))

    ir = _multi_module_ir()
    ir["erd_diagrams"] = [ir["erd_diagrams"][0]]
    ir["erd_diagrams"][0]["diagram_type"] = "db-schema"
    for erd, png in zip(ir["erd_diagrams"], (erd0_png,), strict=True):
        erd["image_path"] = str(png)
        erd["renderer_version"] = "diagram-design@2.6"
        erd["content_hash"] = ir_utils.compute_erd_fingerprint(
            ir, erd, renderer_version="diagram-design@2.6"
        )

    def _make_mapping(*, semantic_done: bool, omit_check_and_partition: bool = False) -> dict:
        tbl_ops = [
            {
                "op": "replace_paragraph_token",
                "relative_ref": "p:0",
                "token": "{{table_name}}",
                "source": "name",
            },
            {
                "op": "populate_table_rows",
                "relative_ref": "tbl:0",
                "source": "columns",
                "template_row_index": 1,
                "columns": [
                    {"col_index": 0, "source": "name"},
                    {"col_index": 1, "source": "data_type"},
                    {"col_index": 2, "source": "$derived.key_flag"},
                ],
            },
            {
                "op": "replace_paragraph_token",
                "relative_ref": "p:1",
                "token": "{{constraints}}",
                "source": (
                    "$derived.primary_key_summary"
                    if omit_check_and_partition
                    else "$derived.all_constraints_summary"
                ),
            },
            {
                "op": "replace_paragraph_token",
                "relative_ref": "p:2",
                "token": "{{indexes}}",
                "source": "indexes",
                "default_if_missing": "None",
            },
            {
                "op": "replace_paragraph_token",
                "relative_ref": "p:3",
                "token": "{{partition}}",
                "source": (
                    "description" if omit_check_and_partition else "$derived.partition_summary"
                ),
                "default_if_missing": "None",
            },
        ]
        # Replace indexes with a clean index name summary via literal/path
        tbl_ops[3] = {
            "op": "replace_paragraph_token",
            "relative_ref": "p:2",
            "token": "{{indexes}}",
            "source": "indexes.0.name",
            "default_if_missing": "None",
        }
        return {
            "mapping_version": "1.0.0",
            "template_content_sha256": inspection["source"]["content_sha256"],
            "erd_policy": {
                "required": True,
                "status": "ready",
                "semantic_review_completed": semantic_done,
            },
            "operations": [
                {
                    "id": "title",
                    "op": "replace_paragraph_token",
                    "target": "p:1",
                    "token": "{{system_name}}",
                    "source": "metadata.system_name",
                    "required": True,
                },
                {
                    "id": "erd-blocks",
                    "op": "repeat_block",
                    "source": "erd_diagrams",
                    "block": {"bookmark": "ERD_PROTO"},
                    "required": True,
                    "item_operations": [
                        {
                            "op": "replace_paragraph_token",
                            "relative_ref": "p:0",
                            "token": "{{erd_title}}",
                            "source": "title",
                        },
                        {
                            "op": "insert_erd_image",
                            "relative_ref": "p:1",
                            "token": "{{erd_image}}",
                            "source": "image_path",
                        },
                    ],
                },
                {
                    "id": "table-blocks",
                    "op": "repeat_block",
                    "source": "tables",
                    "block": {"bookmark": "TBL_PROTO"},
                    "required": True,
                    "item_operations": tbl_ops,
                },
            ],
            "unresolved_mappings": [],
        }

    # Case A: All ERDs embedded, but semantic_review_completed=False -> MUST stay draft!
    out_draft = tmp_path / "draft_unreviewed.docx"
    rep_draft = build_docx.build_docx(
        ir, tpl, _make_mapping(semantic_done=False), out_draft, workspace_root=tmp_path
    )
    assert rep_draft.passed, rep_draft.errors
    assert rep_draft.document_status == "draft"
    assert "DOCX-ERD-REVIEW-PENDING" in {w.code for w in rep_draft.warnings}

    # Case B: All gates satisfied -> transitions to ready_for_review!
    out_ready = tmp_path / "ready_for_review.docx"
    rep_ready = build_docx.build_docx(
        ir, tpl, _make_mapping(semantic_done=True), out_ready, workspace_root=tmp_path
    )
    assert rep_ready.passed, rep_ready.errors
    assert rep_ready.document_status == "draft"  # Rendering is a separate gate.
    assert len(rep_ready.embedded_erd_blocks) == 1
    assert all(b["has_drawing_in_block"] for b in rep_ready.embedded_erd_blocks)

    # Verify page width & aspect ratio constraints on wide and tall images
    wide_blk = rep_ready.embedded_erd_blocks[0]
    wide_ratio = wide_blk["embedded_width_inches"] / wide_blk["embedded_height_inches"]
    assert wide_blk["embedded_width_inches"] <= wide_blk["available_width_inches"]
    assert abs(wide_ratio - 2.0) < 0.02
    tall_w, tall_h = build_docx._fit_image_dimensions_inches(800, 2400, avail_w=6.0, avail_h=9.0)
    assert tall_w <= 6.0 and tall_h <= 9.0
    assert abs(tall_w / tall_h - (1 / 3)) < 0.02

    # The original cover artwork and exactly one ERD must exist in output.
    out_doc = Document(str(out_ready))
    drawings_count, img_hashes = build_docx._collect_embedded_image_hashes(out_doc)
    assert drawings_count == 2
    assert ir_utils.compute_file_sha256(cover_png) in img_hashes
    for png in (erd0_png,):
        assert ir_utils.compute_file_sha256(png) in img_hashes

    # Case C: Omitted CHECK constraint & partition cannot silently escape QA!
    out_omitted = tmp_path / "omitted_content.docx"
    rep_omitted = build_docx.build_docx(
        ir,
        tpl,
        _make_mapping(semantic_done=True, omit_check_and_partition=True),
        out_omitted,
        workspace_root=tmp_path,
    )
    assert not rep_omitted.passed
    assert rep_omitted.document_status == "draft"
    omitted_codes = {e.code for e in rep_omitted.errors}
    assert "DOCX-MISSING-CHECK" in omitted_codes
    assert "DOCX-MISSING-PARTITION" in omitted_codes
