"""Regression evidence using synthetic inputs only; no actual corporate-template sign-off."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from openpyxl.chart import BarChart, Reference
from PIL import Image

import install_skill
from scripts import build_docx, diff_ir, ir_utils, parse_input, qa_check
from tests.test_portability import (
    _make_mapping_for_template,
    _make_synthetic_ir,
    _make_synthetic_template,
)


def _small_ir():
    return {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "metadata": {"system_name": "Synthetic", "version": "N/A"},
        "tables": [
            {
                "name": "users",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "nullable": False, "is_pk": True},
                    {"name": "code", "data_type": "VARCHAR(20)", "nullable": True},
                ],
            }
        ],
    }


def _basic_document(tmp_path):
    template = tmp_path / "template.docx"
    doc = Document()
    doc.add_heading("Table users", 2)
    table = doc.add_table(rows=2, cols=3)
    for cell, text in zip(table.rows[0].cells, ["Name", "Type", "Key"], strict=True):
        cell.text = text
    doc.save(template)
    mapping = {
        "template_content_sha256": ir_utils.compute_file_sha256(template),
        "erd_policy": {"required": False},
        "operations": [
            {
                "op": "populate_table_rows",
                "target": "tbl:0",
                "source": "tables.0.columns",
                "template_row_index": 1,
                "columns": [
                    {"col_index": 0, "source": "name"},
                    {"col_index": 1, "source": "$derived.data_type_with_length"},
                    {"col_index": 2, "source": "$derived.key_flag"},
                ],
            }
        ],
    }
    return template, mapping


def test_split_token_replacement_is_finite_and_replaces_every_original_occurrence():
    doc = Document()
    para = doc.add_paragraph()
    para.add_run("N/").bold = True
    para.add_run("A then N/A and N/")
    para.add_run("A")
    assert build_docx._replace_token_in_paragraph(para, "N/A", "N/A (excluded)")
    assert para.text == "N/A (excluded) then N/A (excluded) and N/A (excluded)"
    assert para.runs[0].bold


def test_newlines_are_word_breaks_and_existing_page_break_survives():
    doc = Document()
    para = doc.add_paragraph("{{value}}")
    para.runs[0].add_break(WD_BREAK.PAGE)
    build_docx._replace_token_in_paragraph(para, "{{value}}", "first\nsecond")
    assert "first\nsecond" in para.text
    assert all("\n" not in (node.text or "") for node in para._p.iter(qn("w:t")))
    assert len([br for br in para._p.iter(qn("w:br")) if br.get(qn("w:type")) == "page"]) == 1


def test_inline_content_control_is_replaced_in_place():
    doc = Document()
    para = doc.add_paragraph()
    sdt = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    run, text = OxmlElement("w:r"), OxmlElement("w:t")
    text.text = "{{project}}"
    run.append(text)
    content.append(run)
    sdt.append(content)
    para._p.append(sdt)
    assert build_docx._replace_token_in_paragraph(para, "{{project}}", "Project A")
    assert [t.text for t in para._p.iter(qn("w:t"))] == ["Project A"]
    build_docx._set_paragraph_text_preserving_format(para, "Project B")
    assert "".join(t.text or "" for t in para._p.iter(qn("w:t"))) == "Project B"


def test_existing_soft_breaks_and_tabs_do_not_duplicate_on_token_replacement():
    doc = Document()
    para = doc.add_paragraph("A\n{{x}}\tB\n{{x}}")
    assert build_docx._replace_token_in_paragraph(para, "{{x}}", "new\nvalue")
    assert para.text == "A\nnew\nvalue\tB\nnew\nvalue"


def test_paragraph_property_order_and_clone_ids():
    doc = Document()
    para = doc.add_paragraph("sample")
    props = para._p.get_or_add_pPr()
    props.append(OxmlElement("w:numPr"))
    props.append(OxmlElement("w:jc"))
    build_docx._strip_paragraph_numbering(para)
    assert list(props).index(props.find(qn("w:ind"))) < list(props).index(props.find(qn("w:jc")))
    para._p.set("{http://schemas.microsoft.com/office/word/2010/wordml}paraId", "00000042")
    for _ in range(2):
        node = OxmlElement("wp:docPr")
        node.set("id", "1")
        para._p.append(node)
    para._p.addnext(copy.deepcopy(para._p))
    build_docx._unique_ooxml_ids(doc)
    ids = [node.get("id") for node in doc.element.iter(qn("wp:docPr"))]
    assert len(ids) == len(set(ids))
    para_ids = [
        node.get("{http://schemas.microsoft.com/office/word/2010/wordml}paraId")
        for node in doc.element.iter(qn("w:p"))
    ]
    assert len(para_ids) == len(set(para_ids))


def test_bom_sql_types_and_all_schema_error_paths(tmp_path):
    path = tmp_path / "bom.json"
    path.write_text('{"ok": true}', encoding="utf-8-sig")
    assert ir_utils.load_json(path)["ok"]
    assert ir_utils.format_data_type({"data_type": "VARCHAR2", "length": 40}) == "VARCHAR2(40)"
    assert ir_utils.format_data_type({"data_type": "NUMBER", "precision": 10}) == "NUMBER(10)"
    assert ir_utils.format_data_type({"data_type": "NUMBER"}) == "NUMBER"
    bad = _small_ir()
    bad["tables"][0]["columns"][0]["data_type"] = 42
    bad["tables"][0]["columns"][1]["nullable"] = "yes"
    errors = qa_check.evaluate_qa(bad).errors
    assert {e.target for e in errors} >= {
        "$.tables[0].columns[0].data_type",
        "$.tables[0].columns[1].nullable",
    }


@pytest.mark.parametrize(
    "previous,current",
    [
        ("DECIMAL(10,2)", "DECIMAL(10,4)"),
        ("NVARCHAR(MAX)", "NVARCHAR(50)"),
        ("INT UNSIGNED", "INT"),
    ],
)
def test_narrowing_is_breaking(previous, current):
    assert diff_ir._assess_type_change_risk(previous, current)[0]


def test_input_type_nullable_confirmation_and_pk_conflict():
    ir = _small_ir()
    col = ir["tables"][0]["columns"][0]
    col.update(input_data_type="INT", input_nullable=True)
    assert "QA-INPUT-ADJUSTMENT" in {e.code for e in qa_check.evaluate_qa(ir).errors}
    col["input_adjustment_approval"] = {"approval_reference": "synthetic confirmation"}
    assert qa_check.evaluate_qa(ir).passed
    col["nullable"] = True
    assert "QA-PK-NULLABLE" in {e.code for e in qa_check.evaluate_qa(ir).errors}
    col["confirmation_status"] = "confirmed"
    assert "QA-SCHEMA" in {e.code for e in qa_check.evaluate_qa(ir).errors}


def test_fabricated_missing_bounds_block_and_exact_sheet_types_pass():
    ir = _small_ir()
    ir["tables"][0]["columns"].append(
        {
            "name": "amount",
            "data_type": "DECIMAL",
            "precision": 18,
            "scale": 2,
            "nullable": True,
            "input_data_type": "DECIMAL",
            "status": "proposed",
        }
    )
    code_col = ir["tables"][0]["columns"][1]
    code_col.update(input_data_type="VARCHAR", status="proposed")

    # Adding missing bounds on unbounded Sheet types without user approval MUST block.
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    fabricated_errors = [e for e in report.errors if e.code == "QA-INPUT-BOUND-FABRICATED"]
    assert len(fabricated_errors) == 2

    # Claiming status='confirmed' without approval for added bounds also blocks.
    code_col["status"] = "confirmed"
    assert "QA-INPUT-BOUND-FABRICATED" in {e.code for e in qa_check.evaluate_qa(ir).errors}

    # Changing an explicitly supplied Sheet bound or base type blocks as QA-INPUT-ADJUSTMENT.
    code_col.update(input_data_type="VARCHAR(10)", status="proposed")
    assert "QA-INPUT-ADJUSTMENT" in {e.code for e in qa_check.evaluate_qa(ir).errors}
    code_col.update(input_data_type="NVARCHAR", status="proposed")
    assert "QA-INPUT-ADJUSTMENT" in {e.code for e in qa_check.evaluate_qa(ir).errors}

    # Keeping bare unbounded Sheet types verbatim passes cleanly without warnings.
    ir["tables"][0]["columns"][2].update(
        data_type="DECIMAL",
        precision=None,
        scale=None,
        input_data_type="DECIMAL",
        status="confirmed",
    )
    code_col.update(data_type="VARCHAR", length=None, input_data_type="VARCHAR", status="confirmed")
    clean_report = qa_check.evaluate_qa(ir)
    assert clean_report.passed
    assert not any(
        e.code in {"QA-INPUT-BOUND-FABRICATED", "QA-INPUT-ADJUSTMENT"}
        for e in clean_report.errors
    )

    # Explicit user approval still permits an intentional bound adjustment when confirmed.
    code_col.update(
        data_type="VARCHAR(20)",
        input_data_type="VARCHAR",
        input_adjustment_approval={"approved_by": "SA", "approval_reference": "chat#42"},
    )
    assert qa_check.evaluate_qa(ir).passed


def test_chartsheet_and_equals_prefixed_text(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append([1, 2])
    ws.append([2, 3])
    ws["C1"] = "= 1 (Active)"
    ws["C1"].data_type = "s"
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=1, max_col=2, min_row=1, max_row=2))
    book.create_chartsheet("Chart").add_chart(chart)
    path = tmp_path / "chart.xlsx"
    book.save(path)
    result = parse_input.extract_workbook(path)
    assert result["summary"]["formula_cell_count"] == 0
    assert result["summary"]["sheet_count"] == 1
    assert any("Chartsheet" in warning for warning in result["warnings"])


def test_stale_erd_is_rejected_by_real_cli_and_default_boundary(tmp_path):
    png = tmp_path / "model.png"
    Image.new("RGB", (300, 200), "white").save(png)
    ir = _make_synthetic_ir(image_path="model.png")
    ir["tables"][0]["columns"][1]["data_type"] = "VARCHAR(40)"
    path = ir_utils.save_json(ir, tmp_path / "ir.json")
    process = subprocess.run(
        [
            sys.executable,
            str(Path(qa_check.__file__)),
            "--ir",
            str(path),
            "--stage",
            "delivery",
            "--check-erd-artifacts",
            "--json",
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert process.returncode == 1
    assert "QA-ERD-STALE" in {e["code"] for e in json.loads(process.stdout)["errors"]}
    assert not ir_utils.is_safe_workspace_path(tmp_path / "model.png", tmp_path / "child")
    assert (
        ir_utils.resolve_workspace_path(r"images\model.png", tmp_path)
        == tmp_path / "images/model.png"
    )


def test_oversize_png_fails_without_pillow_crash(tmp_path, monkeypatch):
    path = tmp_path / "tiny.png"
    Image.new("RGB", (10, 10), "white").save(path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    ir = _make_synthetic_ir(image_path=str(path))
    assert not qa_check.evaluate_erd_artifacts(ir, workspace_root=tmp_path).passed
    assert not ir_utils.can_reuse_erd_artifact(
        ir["erd_diagrams"][0], ir["erd_diagrams"][0]["content_hash"], workspace_root=tmp_path
    )[0]


def test_replace_sample_erd_preserves_cover_and_real_section(tmp_path):
    old_png, new_png, logo = [tmp_path / name for name in ("old.png", "new.png", "logo.png")]
    for path, color in zip((old_png, new_png, logo), ("red", "blue", "green"), strict=True):
        Image.new("RGB", (400, 200), color).save(path, dpi=(96, 96))
    template = _make_synthetic_template(tmp_path / "template.docx")
    doc = Document(template)
    doc.paragraphs[0].add_run().add_picture(str(logo), width=Inches(1))
    image_para = next(p for p in doc.paragraphs if p.text == "{{erd_image}}")
    image_para.add_run().add_picture(str(old_png), width=Inches(2))
    image_para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    image_para.paragraph_format.line_spacing = Pt(12)
    doc.save(template)
    ir = _make_synthetic_ir(image_path="new.png")
    mapping = _make_mapping_for_template(build_docx.inspect_template(template))
    output = tmp_path / "output.docx"
    report = build_docx.build_docx(ir, template, mapping, output, workspace_root=tmp_path)
    assert report.passed, report.errors
    count, hashes = build_docx._collect_embedded_image_hashes(Document(output))
    assert count == 2
    assert hashes == {ir_utils.compute_file_sha256(logo), ir_utils.compute_file_sha256(new_png)}
    assert all(
        p.paragraph_format.line_spacing_rule != WD_LINE_SPACING.EXACTLY
        for p in Document(output).paragraphs
        if p._p.find(f".//{qn('w:drawing')}") is not None
    )


def test_actual_image_section_and_indent_are_used():
    doc = Document()
    doc.sections[0].page_width = Inches(12)
    doc.add_section(WD_SECTION_START.NEW_PAGE).page_width = Inches(8)
    para = doc.add_paragraph()
    para.paragraph_format.left_indent = Inches(1)
    width, _ = build_docx._compute_available_image_box_inches(doc, para)
    section = doc.sections[1]
    expected = 8 - section.left_margin.inches - section.right_margin.inches - 1
    assert width == pytest.approx(expected)


def test_header_footer_edit_stable_cells_and_sample_rows(tmp_path):
    template, mapping = _basic_document(tmp_path)
    doc = Document(template)
    doc.sections[0].header.paragraphs[0].text = "Project {{name}}"
    doc.sections[0].footer.paragraphs[0].text = "{{obsolete}}"
    for text in ("sample 2", "sample 3"):
        doc.tables[0].add_row().cells[0].text = text
    doc.save(template)
    mapping["template_content_sha256"] = ir_utils.compute_file_sha256(template)
    mapping["operations"][0]["sample_row_end"] = 3
    mapping["operations"].extend(
        [
            {
                "op": "replace_paragraph_token",
                "target": "header:0:default:p:0",
                "token": "{{name}}",
                "literal": "New Project",
            },
            {"op": "set_table_cell", "target": "tbl:0:r0:c0", "literal": "Column"},
            {
                "op": "replace_paragraph_token",
                "target": "footer:0:default:p:0",
                "token": "{{obsolete}}",
                "literal": None,
            },
        ]
    )
    assert build_docx.inspect_template(template)["stories"]
    output = tmp_path / "output.docx"
    report = build_docx.build_docx(_small_ir(), template, mapping, output)
    assert report.passed, report.errors
    result = Document(output)
    assert len(result.tables[0].rows) == 3
    assert result.tables[0].cell(0, 0).text == "Column"
    assert result.sections[0].header.paragraphs[0].text == "Project New Project"
    assert result.sections[0].footer.paragraphs[0].text == ""


def test_atomic_failure_keeps_existing_output_and_readonly_source(tmp_path):
    template, mapping = _basic_document(tmp_path)
    output = tmp_path / "output.docx"
    output.write_bytes(b"previous completed output")
    mapping["operations"].append({"op": "unsupported"})
    with pytest.raises(build_docx.DocxBuildError):
        build_docx.build_docx(_small_ir(), template, mapping, output)
    assert output.read_bytes() == b"previous completed output"
    mapping["operations"].pop()
    template.chmod(0o444)
    try:
        assert build_docx.build_docx(_small_ir(), template, mapping, output).passed
    finally:
        template.chmod(0o666)


def test_optional_omission_and_review_hash_gates(tmp_path):
    template, mapping = _basic_document(tmp_path)
    ir = _small_ir()
    ir["tables"][0]["indexes"] = [{"name": "idx_code", "columns": ["code"]}]
    doc = Document(template)
    doc.add_paragraph("{{erd}}")
    doc.save(template)
    mapping["template_content_sha256"] = ir_utils.compute_file_sha256(template)
    Image.new("RGB", (300, 200), "white").save(tmp_path / "erd.png")
    ir["erd_diagrams"] = [
        {
            "id": "all",
            "level": 1,
            "diagram_type": "db-schema",
            "title": "Synthetic schema",
            "tables": ["users"],
            "stub_tables": [],
            "image_path": "erd.png",
        }
    ]
    diagram = ir["erd_diagrams"][0]
    diagram["content_hash"] = ir_utils.compute_erd_fingerprint(ir, diagram)
    mapping["erd_policy"] = {"required": True, "status": "ready", "semantic_review_completed": True}
    mapping["operations"].append(
        {
            "op": "insert_erd_image",
            "target": "p:1",
            "token": "{{erd}}",
            "source": "erd_diagrams.0.image_path",
        }
    )
    mapping["unresolved_mappings"] = [
        {"ir_path": "tables[*].indexes", "required": False, "reason": "No permitted Part 2 slot"}
    ]
    output = tmp_path / "output.docx"
    report = build_docx.build_docx(ir, template, mapping, output)
    assert report.passed and report.document_status == "draft"
    # Synthetic recorded review evidence exercises the gate, not actual visual inspection.
    mapping["design_review"] = {
        "completed": True,
        "reviewed_ir_sha256": ir_utils.compute_content_hash(ir),
    }
    mapping["document_review"] = {
        "completed": True,
        "renderer": "synthetic test renderer",
        "rendered_docx_sha256": ir_utils.compute_file_sha256(output),
        "page_count": 2,
        "reviewed_pages": [1, 2],
    }
    assert (
        build_docx.verify_docx(template, ir, mapping, output).document_status == "ready_for_review"
    )
    mapping["document_review"]["reviewed_pages"] = [1]
    assert build_docx.verify_docx(template, ir, mapping, output).document_status == "draft"


def test_every_update_needs_confirmation_bound_to_files_and_ir(tmp_path):
    template, mapping = _basic_document(tmp_path)
    ir = _small_ir()
    output = tmp_path / "output.docx"
    with pytest.raises(build_docx.DocxBuildError, match="confirmation"):
        build_docx.build_docx(ir, template, mapping, output, previous_docx_path=template)
    assert not output.exists()
    mapping["update_context"] = {
        "confirmation": {
            "approval_reference": "synthetic actual confirmation",
            "previous_docx_sha256": ir_utils.compute_file_sha256(template),
            "proposed_ir_sha256": ir_utils.compute_content_hash(ir),
        }
    }
    assert build_docx.build_docx(ir, template, mapping, output, previous_docx_path=template).passed
    ir["metadata"]["version"] = "changed after confirmation"
    with pytest.raises(build_docx.DocxBuildError, match="stale"):
        build_docx.build_docx(ir, template, mapping, output, previous_docx_path=template)


def test_installer_copy_fallback_user_scope_refresh_and_uninstall(tmp_path, monkeypatch):
    home = tmp_path / "synthetic home"
    home.mkdir()

    def no_links(*_):
        raise OSError("links unavailable in synthetic environment")

    monkeypatch.setattr(install_skill, "_link_directory", no_links)
    result = install_skill.install(tmp_path, scope="user", user_root=home)
    assert result["claude_mode"] == "copy"
    assert "links unavailable" in result["link_fallback_reason"]
    assert (
        install_skill.install(tmp_path, scope="user", user_root=home, check=True)["status"]
        == "verified"
    )
    assert (
        install_skill.install(tmp_path, scope="user", user_root=home, refresh=True)["status"]
        == "installed"
    )
    assert (
        install_skill.install(tmp_path, scope="user", user_root=home, uninstall=True)["status"]
        == "uninstalled"
    )
    assert not Path(result["shared_skill"]).exists()
    assert not Path(result["claude_skill"]).exists()


def test_partial_confirmed_table_pk_rename_remaps_preserved_dependents():
    previous = _small_ir()
    previous["tables"].append(
        {
            "name": "items",
            "columns": [
                {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                {
                    "name": "user_id",
                    "data_type": "BIGINT",
                    "is_fk": True,
                    "fk_ref": {"table": "users", "column": "id"},
                },
            ],
        }
    )
    current = copy.deepcopy(previous)
    current["tables"] = [current["tables"][0]]
    current["tables"][0]["name"] = "members"
    current["tables"][0]["columns"][0]["name"] = "member_id"
    report = diff_ir.diff_ir(
        previous,
        current,
        input_scope="partial",
        renames={
            "tables": [{"previous": "users", "current": "members", "confirmed": True}],
            "columns": [
                {"table": "users", "previous": "id", "current": "member_id", "confirmed": True}
            ],
        },
    )
    assert report["preserved_out_of_scope_tables"] == ["items"]
    assert {c["category"] for c in report["changes"]} >= {"table_renamed", "column_renamed"}
    with pytest.raises(diff_ir.IRDiffError, match="schema"):
        diff_ir.diff_ir(previous, {"tables": [42]}, input_scope="partial")


def test_shared_column_single_and_composite_fks_are_both_retained():
    ir = _small_ir()
    ir["tables"] = [
        {"name": "tenants", "columns": [{"name": "id", "data_type": "BIGINT", "is_pk": True}]},
        {
            "name": "accounts",
            "columns": [
                {"name": "tenant_id", "data_type": "BIGINT", "is_pk": True},
                {"name": "id", "data_type": "BIGINT", "is_pk": True},
            ],
        },
        {
            "name": "items",
            "columns": [
                {"name": "id", "data_type": "BIGINT", "is_pk": True},
                {
                    "name": "tenant_id",
                    "data_type": "BIGINT",
                    "is_fk": True,
                    "fk_ref": {"table": "tenants", "column": "id"},
                },
                {"name": "account_id", "data_type": "BIGINT", "is_fk": True},
            ],
            "constraints": {
                "foreign_keys": [
                    {
                        "columns": ["tenant_id", "account_id"],
                        "ref_table": "accounts",
                        "ref_columns": ["tenant_id", "id"],
                    }
                ]
            },
        },
    ]
    assert qa_check.evaluate_qa(ir).passed
    fks = ir_utils.extract_table_foreign_keys(ir["tables"][-1])
    assert len(fks) == 2
    assert "tenant_id -> tenants.id" in build_docx._format_fk_summary(ir["tables"][-1])


def test_repeat_block_populates_two_column_metadata_cells(tmp_path):
    template = tmp_path / "template.docx"
    doc = Document()
    doc.add_heading("{{table}}", 2)
    metadata = doc.add_table(rows=2, cols=2)
    metadata.cell(0, 0).text = "Table"
    metadata.cell(1, 0).text = "PK"
    columns = doc.add_table(rows=2, cols=3)
    for cell, value in zip(columns.rows[0].cells, ["Column", "Type", "Key"], strict=True):
        cell.text = value
    doc.save(template)
    mapping = {
        "template_content_sha256": ir_utils.compute_file_sha256(template),
        "erd_policy": {"required": False},
        "operations": [
            {
                "op": "repeat_block",
                "source": "tables",
                "block": {"start_body_index": 0, "end_body_index": 2},
                "item_operations": [
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:0",
                        "token": "{{table}}",
                        "source": "name",
                    },
                    {"op": "set_table_cell", "relative_ref": "tbl:0:r0:c1", "source": "name"},
                    {
                        "op": "set_table_cell",
                        "relative_ref": "tbl:0:r1:c1",
                        "source": "$derived.primary_key_summary",
                    },
                    {
                        "op": "populate_table_rows",
                        "relative_ref": "tbl:1",
                        "source": "columns",
                        "template_row_index": 1,
                        "columns": [
                            {"col_index": 0, "source": "name"},
                            {"col_index": 1, "source": "$derived.data_type_with_length"},
                            {"col_index": 2, "source": "$derived.key_flag"},
                        ],
                    },
                ],
            }
        ],
    }
    output = tmp_path / "output.docx"
    report = build_docx.build_docx(_small_ir(), template, mapping, output)
    assert report.passed, report.errors
    assert Document(output).tables[0].cell(1, 1).text == "id"


def test_fk_flags_do_not_replace_explicit_relationship_mappings(tmp_path):
    template, mapping = _basic_document(tmp_path)
    ir = _small_ir()
    ir["tables"][0]["columns"][1].update(
        data_type="BIGINT", is_fk=True, fk_ref={"table": "users", "column": "id"}
    )
    report = build_docx.build_docx(ir, template, mapping, tmp_path / "output.docx")
    assert "DOCX-MISSING-FK" in {error.code for error in report.errors}


def test_changed_triggers_input_flags_and_auto_codes_are_in_diff():
    previous = _small_ir()
    current = copy.deepcopy(previous)
    current["tables"][0]["columns"][1]["input_filter"] = True
    current["tables"][0]["triggers"] = [{"name": "trg_code", "status": "confirmed"}]
    current["auto_codes"] = [{"code_name": "code", "column_name": "code", "code_rule": "sequence"}]
    report = diff_ir.diff_ir(previous, current, input_scope="full")
    assert {change["category"] for change in report["changes"]} >= {
        "column_input_filter_changed",
        "triggers_changed",
        "auto_codes_changed",
    }


def test_update_preserves_unmapped_cells_in_a_modified_table(tmp_path):
    template, mapping = _basic_document(tmp_path)
    doc = Document(template)
    doc.tables[0].add_row().cells[0].text = "Manual implementation rationale"
    doc.save(template)
    mapping["template_content_sha256"] = ir_utils.compute_file_sha256(template)
    ir = _small_ir()
    mapping["operations"].append(
        {"op": "set_table_cell", "target": "tbl:0:r2:c1", "literal": "updated adjacent metadata"}
    )
    mapping["update_context"] = {
        "confirmation": {
            "approval_reference": "synthetic confirmation",
            "previous_docx_sha256": ir_utils.compute_file_sha256(template),
            "proposed_ir_sha256": ir_utils.compute_content_hash(ir),
        }
    }
    output = tmp_path / "output.docx"
    report = build_docx.build_docx(ir, template, mapping, output, previous_docx_path=template)
    assert report.passed, report.errors
    changed = Document(output)
    for row in changed.tables[0].rows:
        if row.cells[0].text == "Manual implementation rationale":
            row.cells[0].text = ""
    changed.save(output)
    verified = build_docx.verify_docx(template, ir, mapping, output, previous_docx_path=template)
    assert "DOCX-MANUAL-CONTENT-LOST" in {e.code for e in verified.errors}
