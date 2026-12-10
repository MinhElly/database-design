"""BA-input design output: evidence flags, change history and template-driven ERDs."""

import copy

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from scripts import build_docx, ir_utils


@pytest.mark.parametrize("column,expected", [
    ({"nullable": False, "is_pk": True}, ""),
    ({"nullable": False, "status": "confirmed"}, ""),
    ({"nullable": True}, ""),
    ({}, ""),
    ({"input_required": False, "nullable": False}, ""),
    ({"input_required": True, "nullable": False}, "N"),
])
def test_nullable_displays_ba_evidence_not_designer_inference(column, expected):
    assert build_docx._resolve_derived("$derived.nullable_flag", column) == expected


def test_descriptive_constraints_do_not_emit_sql_or_duplicate_pk():
    table = {"columns": [{"name": "id", "is_pk": True}], "constraints": {
        "unique_constraints": [{"columns": ["id"]}, {"columns": ["a", "b"]}],
        "check_constraints": [
            {"expression": "state IN ('ACTIVE', 'LOCKED')",
             "description": "Trạng thái cho phép: ACTIVE, LOCKED."},
            {"expression": "a > 0"},
        ],
    }}
    summary = build_docx._resolve_derived("$derived.all_constraints_summary", table)
    assert "Duy nhất: a, b" in summary
    assert "Trạng thái cho phép: ACTIVE, LOCKED." in summary
    assert "UNIQUE (" not in summary and "CHECK (" not in summary and "a > 0" not in summary
    assert "Duy nhất: id" not in summary
    assert build_docx._format_fk_summary(table) == ""


def test_new_and_updated_revision_rows_preserve_history_without_made_up_versions():
    original = ir_utils.build_revision_entry(mode="create", operation_date="08/12/2026")
    assert original["change_desc"] == original["change_location"] == "Tạo mới"
    assert original["change_source"] == original["old_version"] == original["new_version"] == "N/A"
    history = [original]
    baseline = copy.deepcopy(history)
    history.append(ir_utils.build_revision_entry(
        mode="update", operation_date="09/12/2026", changes=[
            "Bảng member thêm trường decision_date: ngày quyết định",
            "Bảng member đổi độ dài trường name từ 50 thành 100",
        ], old_version="1.0", new_version="1.1",
    ))
    assert history[:1] == baseline
    update = history[1]
    assert update["change_location"] == "Chỉnh sửa"
    assert update["change_desc"].splitlines() == [
        "- Bảng member thêm trường decision_date: ngày quyết định",
        "- Bảng member đổi độ dài trường name từ 50 thành 100",
    ]
    assert update["old_version"] == "1.0" and update["new_version"] == "1.1"
    with pytest.raises(ValueError, match="actual change"):
        ir_utils.build_revision_entry(mode="update", operation_date="09/12/2026")


def test_template_palette_and_page_size_drive_artifact_reuse(tmp_path):
    template = tmp_path / "template.docx"
    doc = Document()
    doc.add_paragraph("Header").add_run(" Brand").font.color.rgb = RGBColor.from_string("A91030")
    table = doc.add_table(rows=1, cols=1)
    fill = OxmlElement("w:shd")
    fill.set(qn("w:fill"), "FBE4D5")
    table.cell(0, 0)._tc.get_or_add_tcPr().append(fill)
    doc.save(template)
    inspection = build_docx.inspect_template(template)
    style = inspection["visual_style"]
    assert "#A91030" in style["text_colors"] and "#FBE4D5" in style["fills"]
    ir = {"tables": [{"name": "member", "columns": [
        {"name": "id", "data_type": "UUID", "is_pk": True}]}],
        "brand_profile": {"source_template_sha256": inspection["source"]["content_sha256"],
                          "palette": style},
        "layout_config": {"page": inspection["sections"][0]}}
    erd = {"id": "all", "level": 1, "tables": ["member"]}
    fingerprint = ir_utils.compute_erd_fingerprint(ir, erd)
    ir["brand_profile"]["palette"]["fills"] = {"#FFFFFF": 1}
    assert ir_utils.compute_erd_fingerprint(ir, erd) != fingerprint
    ir["layout_config"]["page"]["page_width_mm"] += 10
    assert ir_utils.compute_erd_fingerprint(ir, erd) != fingerprint


def test_relationship_endpoints_distinguish_optional_many_and_shared_pk():
    table = {"columns": [
        {"name": "id", "is_pk": True}, {"name": "user_id", "nullable": False},
    ]}
    fk = {"columns": ["user_id"]}
    assert ir_utils.relationship_multiplicity(table, fk) == {
        "referenced_per_source": "1", "sources_per_referenced": "0..N"}
    table["columns"][1]["nullable"] = True
    assert ir_utils.relationship_multiplicity(table, fk)["referenced_per_source"] == "0..1"
    table["constraints"] = {"unique_constraints": [{"columns": ["user_id"]}]}
    assert ir_utils.relationship_multiplicity(table, fk)["sources_per_referenced"] == "0..1"
    table["columns"][0]["nullable"] = False
    assert ir_utils.relationship_multiplicity(table, {"columns": ["id"]}) == {
        "referenced_per_source": "1", "sources_per_referenced": "0..1"}


def test_generated_word_has_blank_fk_and_nullable_and_unchanged_geometry(tmp_path):
    template = tmp_path / "template.docx"
    doc = Document()
    doc.add_paragraph("{{fk}}")
    table = doc.add_table(rows=2, cols=4)
    for i, label in enumerate(["Field", "Type", "Nullable", "Unique"]):
        table.cell(0, i).text = label
    doc.save(template)
    inspect = build_docx.inspect_template(template)
    ir = {"ir_version": "1.1.0", "target_dbms": "postgresql",
          "metadata": {"system_name": "Example", "version": "chưa cấp"},
          "tables": [{"name": "member", "columns": [
              {"name": "id", "data_type": "UUID", "is_pk": True, "nullable": False},
              {"name": "name", "data_type": "VARCHAR", "length": 100,
               "input_required": True, "nullable": False, "status": "proposed",
               "design_rationale": "Names require a bounded Unicode string."},
          ]}]}
    mapping = {"mapping_version": "1.0.0",
               "template_content_sha256": inspect["source"]["content_sha256"],
               "operations": [
                   {"op": "replace_paragraph_token", "target": "p:0", "token": "{{fk}}",
                    "literal": build_docx._format_fk_summary(ir["tables"][0])},
                   {"op": "populate_table_rows", "target": "tbl:0", "source": "tables.0.columns",
                    "template_row_index": 1, "columns": [
                        {"col_index": i, "source": source} for i, source in enumerate([
                            "name", "$derived.data_type_with_length", "$derived.nullable_flag",
                            "$derived.unique_flag"]) ]},
               ]}
    output = tmp_path / "output.docx"
    build_docx.build_docx(ir, template, mapping, output)
    generated = Document(output)
    assert generated.paragraphs[0].text == ""
    assert [r.cells[2].text for r in generated.tables[0].rows[1:]] == ["", "N"]
    assert [r.cells[1].text for r in generated.tables[0].rows[1:]] == ["UUID", "VARCHAR(100)"]
    assert build_docx.inspect_template(output)["sections"] == inspect["sections"]
    generated.add_paragraph("UNIQUE (id)")
    generated.save(output)
    qa = build_docx.verify_docx(template, ir, mapping, output)
    assert "DOCX-RAW-CONSTRAINT-SQL" in {e.code for e in qa.errors}
    ir["tables"][0]["columns"][1].pop("length")
    qa = build_docx.verify_docx(template, ir, mapping, output)
    # Unbounded VARCHAR from Sheet stays bare 'VARCHAR' (not 'VARCHAR(chưa cấp)').
    assert "DOCX-TYPE-DESIGN-INCOMPLETE" not in {e.code for e in qa.errors}
    assert "DOCX-COLUMN-TYPE" in {e.code for e in qa.errors}
    ir["tables"][0]["columns"][1]["data_type"] = "chưa cấp"
    qa_missing = build_docx.verify_docx(template, ir, mapping, output)
    assert "DOCX-TYPE-DESIGN-INCOMPLETE" in {e.code for e in qa_missing.errors}
