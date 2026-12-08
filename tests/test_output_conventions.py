"""Regression checks for the TKCSDL output conventions from the first pilot."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from docx import Document

from scripts import build_docx, diff_ir, ir_utils, qa_check


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        ({"data_type": "VARCHAR(100)"}, "VARCHAR(100)"),
        ({"data_type": "NVARCHAR", "length": 200}, "NVARCHAR(200)"),
        ({"data_type": "VARCHAR"}, "VARCHAR(chưa cấp)"),
        ({"data_type": "DECIMAL", "precision": 18, "scale": 2}, "DECIMAL(18,2)"),
        ({"data_type": "DECIMAL", "precision": 18}, "DECIMAL(18,chưa cấp)"),
        ({"data_type": "BIGINT"}, "BIGINT"),
        ({"data_type": "BIGINT", "length": "8 byte"}, "BIGINT (độ dài: 8 byte)"),
        ({"data_type": "TEXT"}, "TEXT"),
        ({"data_type": "UUID"}, "UUID"),
        ({"data_type": "BOOLEAN"}, "BOOLEAN"),
        ({"data_type": "VARCHAR", "length": 254, "status": "proposed"}, "VARCHAR(254)"),
    ],
)
def test_types_preserve_supplied_bounds_without_inventing_sizes(
    column: dict, expected: str,
) -> None:
    assert ir_utils.format_data_type(column) == expected


def _ir() -> dict:
    return {
        "ir_version": "1.1.0", "target_dbms": "postgresql",
        "metadata": {"system_name": "Pilot", "version": "chưa cấp", "doc_code": " "},
        "tables": [{
            "name": "items",
            "columns": [
                {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                {"name": "code", "data_type": "VARCHAR", "length": 32, "unique": True},
                {"name": "label", "data_type": "VARCHAR(100)", "unique": False},
                {"name": "note", "data_type": "TEXT"},
            ],
            "constraints": {"primary_key": {"name": "pk_items", "columns": ["id"]}},
            "indexes": [],
            "triggers": [
                {"name": "trg_proposed", "description": "Unsettled", "status": "proposed"}
            ],
        }],
        "erd_diagrams": [{
            "id": "ERD-ALL", "level": 1, "diagram_type": "db-schema",
            "title": "Overall", "tables": ["items"], "stub_tables": [],
        }],
    }


def test_overview_projects_every_field_and_invalidates_on_non_key_type_change() -> None:
    ir = _ir()
    diagram = ir["erd_diagrams"][0]
    assert qa_check.evaluate_qa(ir, stage="delivery").passed
    scope = ir_utils.project_erd_scope(ir, diagram)
    assert scope["tables"][0]["columns"][1]["data_type_with_length"] == "VARCHAR(32)"
    assert [c["name"] for c in scope["tables"][0]["columns"]] == ["id", "code", "label", "note"]
    before = ir_utils.compute_erd_fingerprint(ir, diagram)
    ir["tables"][0]["columns"][1]["length"] = 64
    assert ir_utils.compute_erd_fingerprint(ir, diagram) != before
    ir["erd_diagrams"][0]["stub_tables"] = ["items"]
    assert "QA-ERD-STUB-NOT-ALLOWED" in {
        e.code for e in qa_check.evaluate_qa(ir, stage="delivery").errors
    }


def test_concise_composite_fk_and_confirmed_trigger_only() -> None:
    table = {
        "constraints": {
            "primary_key": {"name": "pk_order", "columns": ["tenant_id", "order_id"]},
            "foreign_keys": [{
                "name": "fk_verbose", "columns": ["tenant_id", "customer_id"],
                "ref_schema": "crm", "ref_table": "customers",
                "ref_columns": ["tenant_id", "id"], "on_delete": "CASCADE",
            }],
        },
    }
    assert build_docx._format_pk_summary(table) == "tenant_id, order_id"
    assert build_docx._format_fk_summary(table) == (
        "tenant_id -> crm.customers.tenant_id; customer_id -> crm.customers.id"
    )
    assert build_docx._format_triggers_summary(table) == "N/A"
    table["triggers"] = [
        {"name": "pending", "status": "pending_confirmation", "description": "Unsettled"},
        {"name": "unknown", "description": "No evidence of confirmation"},
        {"name": "incomplete", "status": "confirmed"},
    ]
    assert build_docx._format_triggers_summary(table) == "N/A"
    table["triggers"].append({"name": "trg_audit", "status": "confirmed", "description": "Audit"})
    assert build_docx._format_triggers_summary(table) == "trg_audit: Audit"


def test_composite_unique_does_not_mark_members_individually_unique() -> None:
    table = {"constraints": {"unique_constraints": [{"columns": ["a", "b"]}]}}
    for name in ("a", "b"):
        assert build_docx._resolve_derived(
            "$derived.unique_flag", {"name": name, "unique": False}, parent_item=table
        ) == ""
    table["constraints"]["unique_constraints"].append({"columns": ["a"]})
    assert build_docx._resolve_derived(
        "$derived.unique_flag", {"name": "a"}, parent_item=table
    ) == "X"


def test_separate_type_bounds_participate_in_fk_qa_and_update_diff() -> None:
    previous = _ir()
    current = copy.deepcopy(previous)
    current["tables"][0]["columns"][1]["length"] = 16
    changes = diff_ir.diff_ir(previous, current, input_scope="full")
    type_changes = [c for c in changes["changes"] if c["category"] == "column_type_changed"]
    assert len(type_changes) == 1
    assert type_changes[0]["potentially_breaking"]
    current["tables"].append({
        "name": "refs", "columns": [
            {"name": "id", "data_type": "BIGINT", "is_pk": True},
            {"name": "code", "data_type": "VARCHAR", "length": 32,
             "fk_ref": {"table": "items", "column": "code"}},
        ],
    })
    assert "QA-FK-TYPE" in {e.code for e in qa_check.evaluate_qa(current).errors}


def test_docx_missing_values_unique_triggers_and_empty_index_table(tmp_path: Path) -> None:
    ir = _ir()
    doc = Document()
    for text in ("{{code}}", "{{customer}}", "2. Thiết kế CSDL", "{{pk}}", "{{trigger}}"):
        doc.add_paragraph(text)
    columns = doc.add_table(rows=2, cols=3)
    for idx, text in enumerate(("Tên trường", "Kiểu dữ liệu và độ dài", "Unique")):
        columns.cell(0, idx).text = text
    index = doc.add_table(rows=2, cols=3)
    for idx in range(3):
        index.cell(0, idx).text = f"Index header {idx}"
        index.cell(1, idx).text = "Sample must be cleared"
    template = tmp_path / "template.docx"
    doc.save(template)
    inspection = build_docx.inspect_template(template)
    mapping = {
        "mapping_version": "1.0.0",
        "template_content_sha256": inspection["source"]["content_sha256"],
        "operations": [
            {"op": "replace_paragraph_token", "target": "p:0", "token": "{{code}}",
             "source": "metadata.doc_code"},
            {"op": "set_paragraph_text", "target": "p:1", "source": "metadata.customer_name"},
            {"op": "replace_paragraph_token", "target": "p:3", "token": "{{pk}}",
             "source": "tables.0", "literal": build_docx._format_pk_summary(ir["tables"][0])},
            {"op": "set_paragraph_text", "target": "p:4", "literal": "N/A"},
            {"op": "populate_table_rows", "target": "tbl:0", "source": "tables.0.columns",
             "template_row_index": 1, "columns": [
                 {"col_index": 0, "source": "name"},
                 {"col_index": 1, "source": "$derived.data_type_with_length"},
                 {"col_index": 2, "source": "$derived.unique_flag"},
             ]},
            {"op": "populate_table_rows", "target": "tbl:1", "source": "tables.0.indexes",
             "template_row_index": 1, "empty_behavior": "keep_empty_row",
             "columns": [{"col_index": 0, "source": "$index1"}]},
        ],
    }
    output = tmp_path / "output.docx"
    # Incomplete fixture intentionally has no rendered ERD; report remains draft.
    build_docx.build_docx(ir, template, mapping, output)
    result = Document(output)
    assert result.paragraphs[0].text == result.paragraphs[1].text == "chưa cấp"
    assert result.paragraphs[3].text == "id"
    assert result.paragraphs[4].text == "N/A"
    assert [row.cells[2].text for row in result.tables[0].rows[1:]] == [
        "", "X", "", ""
    ]
    assert all(cell.text == "" for cell in result.tables[1].rows[1].cells)
    assert result.tables[1].cell(0, 0).text == "Index header 0"
    assert ir["metadata"].get("customer_name") is None
