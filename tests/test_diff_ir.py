"""Deterministic unit tests for structural IR diff, scope safeguards, selective ERDs & Update Mode.

Note: These tests deterministically verify Python diffing, scope rules, ERD reuse
decisions, and DOCX preservation/delivery gates. AI semantic baseline reconstruction
and human impact judgment are evaluated separately in Update Mode smoke tests.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image

from scripts import build_docx, diff_ir, ir_utils


def _base_multi_module_ir() -> dict[str, Any]:
    return {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "target_dbms_version": "16",
        "metadata": {"system_name": "Sanitized Commerce", "version": "1.0"},
        "modules": [
            {"name": "crm", "description": "Customer domain", "source": "sheet"},
            {"name": "sales", "description": "Order domain", "source": "sheet"},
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
                    {"name": "email", "data_type": "VARCHAR(120)", "nullable": True},
                    {"name": "tier", "data_type": "VARCHAR(20)", "default": "'basic'"},
                ],
                "constraints": {
                    "primary_key": {
                        "name": "pk_customers",
                        "columns": ["tenant_id", "customer_id"],
                    },
                    "unique_constraints": [
                        {"name": "uq_customers_email", "columns": ["tenant_id", "email"]}
                    ],
                    "check_constraints": [
                        {"name": "chk_tier", "columns": ["tier"], "expression": "tier <> ''"}
                    ],
                },
                "functional_dependencies": [
                    {"determinant": ["tenant_id", "customer_id"], "dependent": ["email", "tier"]}
                ],
                "indexes": [
                    {"name": "idx_customers_email", "columns": ["tenant_id", "email"]},
                ],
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
                        }
                    ],
                },
                "indexes": [
                    {"name": "idx_orders_cust", "columns": ["tenant_id", "customer_id"]},
                ],
                "partition": {
                    "strategy": "hash",
                    "key_columns": ["tenant_id"],
                },
            },
        ],
        "erd_diagrams": [
            {
                "id": "ERD-01",
                "level": 2,
                "diagram_type": "db-schema",
                "module": "crm",
                "title": "CRM ERD",
                "tables": ["crm.customers"],
                "stub_tables": [],
            },
            {
                "id": "ERD-02",
                "level": 2,
                "diagram_type": "db-schema",
                "module": "sales",
                "title": "Sales ERD",
                "tables": ["sales.orders"],
                "stub_tables": ["crm.customers"],
            },
        ],
    }


def test_identical_irs_and_reordered_order_insensitive_collections_emit_zero_changes() -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)

    # Reorder tables, columns, and modules (order-insensitive collections)
    curr["tables"].reverse()
    curr["modules"].reverse()
    curr["tables"][0]["columns"].reverse()
    curr["tables"][1]["columns"].reverse()

    report = diff_ir.diff_ir(prev, curr, input_scope="full")
    assert report["summary"]["total_changes"] == 0
    assert report["changes"] == []
    assert report["breaking_changes"] == []
    assert report["unresolved_changes"] == []


def test_table_and_column_additions_modifications_and_deletions() -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)

    # 1. Add new table (clear pre-Step-4 ERD list on candidate IR before diff)
    curr["erd_diagrams"] = []
    curr["tables"].append(
        {
            "schema": "sales",
            "name": "shipments",
            "module": "sales",
            "columns": [
                {"name": "shipment_id", "data_type": "BIGINT", "is_pk": True, "nullable": False}
            ],
        }
    )
    # 2. Add NOT NULL column without default (potentially breaking) + remove column `tier`
    cust = curr["tables"][0]
    cust["columns"] = [c for c in cust["columns"] if c["name"] != "tier"]
    cust["constraints"]["check_constraints"] = []
    cust["functional_dependencies"] = [
        {"determinant": ["tenant_id", "customer_id"], "dependent": ["email"]}
    ]
    cust["columns"].append({"name": "country_code", "data_type": "CHAR(2)", "nullable": False})
    # 3. Narrow email VARCHAR(120) -> VARCHAR(80) and tighten nullable -> NOT NULL
    for col in cust["columns"]:
        if col["name"] == "email":
            col["data_type"] = "VARCHAR(80)"
            col["nullable"] = False

    report = diff_ir.diff_ir(prev, curr, input_scope="full")
    cats = {c["category"] for c in report["changes"]}
    assert "table_added" in cats
    assert "column_added" in cats
    assert "column_removed_candidate" in cats
    assert "column_type_changed" in cats
    assert "column_nullability_changed" in cats
    assert "check_constraint_removed" in cats

    # Cross-module FK impact: modifying crm.customers impacts sales.orders & sales module!
    assert "sales.orders" in report["structural_dependencies"].get("crm.customers", [])
    assert "sales.orders" in report["affected_tables"]
    assert "sales" in report["affected_modules"]
    assert "crm" in report["affected_modules"]

    # Unconfirmed column deletion goes into unresolved_changes
    assert any(u["kind"] == "unconfirmed_column_deletion" for u in report["unresolved_changes"])


def test_confirmed_vs_ambiguous_renames() -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)
    # Rename table sales.orders -> sales.sales_orders and column amount -> total_amount
    curr["erd_diagrams"] = []
    curr["tables"][1]["name"] = "sales_orders"
    for col in curr["tables"][1]["columns"]:
        if col["name"] == "amount":
            col["name"] = "total_amount"

    # Confirmed renames
    renames_confirmed = {
        "tables": [
            {"previous": "sales.orders", "current": "sales.sales_orders", "confirmed": True}
        ],
        "columns": [
            {
                "table": "sales.orders",
                "previous": "amount",
                "current": "total_amount",
                "confirmed": True,
            }
        ],
    }
    rep = diff_ir.diff_ir(prev, curr, input_scope="full", renames=renames_confirmed)
    cats = {c["category"] for c in rep["changes"]}
    assert "table_renamed" in cats
    assert "column_renamed" in cats
    assert "table_removed_candidate" not in cats
    assert "column_removed_candidate" not in cats

    # Ambiguous (unconfirmed) rename stays unresolved and is NOT auto-applied
    renames_ambiguous = {
        "tables": [
            {"previous": "sales.orders", "current": "sales.sales_orders", "confirmed": False}
        ]
    }
    rep_amb = diff_ir.diff_ir(prev, curr, input_scope="partial", renames=renames_ambiguous)
    assert any(u["kind"] == "ambiguous_table_rename" for u in rep_amb["unresolved_changes"])
    assert "table_renamed" not in {c["category"] for c in rep_amb["changes"]}


def test_order_sensitive_composite_pk_fk_index_and_partition_and_constraints() -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)

    # Reverse composite PK column order (order-sensitive!)
    curr["tables"][0]["constraints"]["primary_key"]["columns"] = ["customer_id", "tenant_id"]
    # Reverse composite index column order (order-sensitive!)
    curr["tables"][0]["indexes"][0]["columns"] = ["email", "tenant_id"]
    # Add new CHECK constraint & UNIQUE constraint on orders
    curr["tables"][1]["constraints"]["check_constraints"] = [
        {"name": "chk_amt", "columns": ["amount"], "expression": "amount >= 0"}
    ]
    curr["tables"][1]["constraints"]["unique_constraints"] = [
        {"name": "uq_orders_ext", "columns": ["tenant_id", "order_id"]}
    ]
    # Change composite FK column order to match new PK order + change partition strategy
    curr["tables"][1]["constraints"]["foreign_keys"][0]["columns"] = ["customer_id", "tenant_id"]
    curr["tables"][1]["constraints"]["foreign_keys"][0]["ref_columns"] = [
        "customer_id",
        "tenant_id",
    ]
    curr["tables"][1]["partition"] = {
        "strategy": "range",
        "key_columns": ["order_id"],
    }

    report = diff_ir.diff_ir(prev, curr, input_scope="full")
    cats = {c["category"] for c in report["changes"]}
    assert "primary_key_changed" in cats
    assert "index_changed" in cats
    assert "foreign_key_added" in cats
    assert "foreign_key_removed" in cats
    assert "check_constraint_added" in cats
    assert "unique_constraint_added" in cats
    assert "partition_changed" in cats


def test_metadata_only_changes_are_distinguished_from_physical_schema_changes() -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)
    curr["metadata"]["version"] = "1.1"
    curr["tables"][0]["description"] = "Updated customer business description"
    curr["tables"][0]["manual_notes"] = "Preserved stakeholder note"

    report = diff_ir.diff_ir(prev, curr, input_scope="full")
    assert report["summary"]["physical_schema_changes"] == 0
    assert report["summary"]["metadata_only_changes"] >= 3
    assert report["breaking_changes"] == []


def test_input_scope_safeguards_partial_unknown_and_full() -> None:
    prev = _base_multi_module_ir()
    # Candidate contains ONLY crm.customers (sales.orders omitted)
    partial_curr = copy.deepcopy(prev)
    partial_curr["tables"] = [partial_curr["tables"][0]]
    partial_curr["erd_diagrams"] = [partial_curr["erd_diagrams"][0]]

    # 1. Partial scope: absence NEVER implies deletion!
    rep_partial = diff_ir.diff_ir(prev, partial_curr, input_scope="partial")
    assert rep_partial["preserved_out_of_scope_tables"] == ["sales.orders"]
    assert rep_partial["summary"]["destructive_candidates"] == 0
    assert rep_partial["unresolved_changes"] == []

    # 2. Unknown scope: absence NEVER implies deletion; flagged unresolved
    rep_unknown = diff_ir.diff_ir(prev, partial_curr, input_scope="unknown")
    assert rep_unknown["preserved_out_of_scope_tables"] == ["sales.orders"]
    assert rep_unknown["summary"]["destructive_candidates"] == 0
    assert any(u["kind"] == "absent_table_unknown_scope" for u in rep_unknown["unresolved_changes"])

    # 3. Full scope: absence is ONLY a pending deletion candidate requiring explicit confirmation
    rep_full = diff_ir.diff_ir(prev, partial_curr, input_scope="full")
    assert rep_full["summary"]["destructive_candidates"] == 1
    assert any(c["category"] == "table_removed_candidate" for c in rep_full["changes"])
    assert any(u["kind"] == "unconfirmed_table_deletion" for u in rep_full["unresolved_changes"])

    # 4. Partial scope with child-only table referencing untouched baseline parent succeeds
    child_only = copy.deepcopy(prev)
    child_only["tables"] = [copy.deepcopy(prev["tables"][1])]
    child_only["tables"][0]["columns"].append({"name": "note", "data_type": "VARCHAR(100)"})
    child_only["erd_diagrams"] = []
    rep_child = diff_ir.diff_ir(prev, child_only, input_scope="partial")
    assert rep_child["preserved_out_of_scope_tables"] == ["crm.customers"]
    assert rep_child["summary"]["total_changes"] == 1

    # 5. Partial scope with ONLY selected columns/omitted constraints/indexes/partition/notes
    # inside an existing table MUST preserve absent baseline elements (zero deletions!)
    partial_cols = {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "target_dbms_version": "16",
        "metadata": {"system_name": "Sanitized Commerce", "version": "1.0"},
        "modules": prev["modules"],
        "tables": [
            {
                "schema": "sales",
                "name": "orders",
                "module": "sales",
                "columns": [
                    {"name": "order_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "promo_code", "data_type": "VARCHAR(30)", "nullable": True},
                ],
            }
        ],
    }
    rep_partial_cols = diff_ir.diff_ir(prev, partial_cols, input_scope="partial")
    assert rep_partial_cols["summary"]["destructive_candidates"] == 0
    assert set(rep_partial_cols["preserved_out_of_scope_columns"]) == {
        "sales.orders.tenant_id",
        "sales.orders.customer_id",
        "sales.orders.amount",
    }
    assert {c["category"] for c in rep_partial_cols["changes"]} == {"column_added"}

    # Unknown scope with omitted columns preserves them AND flags unresolved_changes
    rep_unknown_cols = diff_ir.diff_ir(prev, partial_cols, input_scope="unknown")
    assert rep_unknown_cols["summary"]["destructive_candidates"] == 0
    assert any(
        u["kind"] == "absent_column_unknown_scope" for u in rep_unknown_cols["unresolved_changes"]
    )


def test_selective_erd_reuse_regeneration_and_missing_previous_artifacts(tmp_path: Path) -> None:
    prev = _base_multi_module_ir()
    png_crm = tmp_path / "erd_crm.png"
    png_sales = tmp_path / "erd_sales.png"
    Image.new("RGB", (800, 400), color=(245, 245, 245)).save(png_crm, format="PNG")
    Image.new("RGB", (800, 400), color=(245, 245, 245)).save(png_sales, format="PNG")

    for erd, png in zip(prev["erd_diagrams"], (png_crm, png_sales), strict=True):
        erd["image_path"] = str(png)
        erd["content_hash"] = ir_utils.compute_erd_fingerprint(
            prev, erd, renderer_version="diagram-design@2.6"
        )

    # Modify ONLY sales.orders (crm.customers untouched) -> ERD-01 reusable, ERD-02 regenerate!
    updated = copy.deepcopy(prev)
    updated["tables"][1]["columns"].append({"name": "currency", "data_type": "CHAR(3)"})

    plan = diff_ir.plan_selective_erd_updates(
        prev, updated, renderer_version="diagram-design@2.6", workspace_root=tmp_path
    )
    assert plan["reusable"] == []  # Legacy multi-diagram plans are never delivery-reusable.
    assert [e["id"] for e in plan["regenerate"]] == ["ERD-01", "ERD-02"]
    assert all(e["reason"] == "requires_single_complete_overall_erd" for e in plan["regenerate"])

    # Missing previous ERD artifacts (Scenario B manual DOCX without cached PNGs) -> regenerate
    prev_no_imgs = copy.deepcopy(prev)
    prev_no_imgs["erd_diagrams"] = []
    updated_no_imgs = copy.deepcopy(updated)
    for erd in updated_no_imgs["erd_diagrams"]:
        erd.pop("image_path", None)
        erd.pop("content_hash", None)

    plan_missing = diff_ir.plan_selective_erd_updates(
        prev_no_imgs,
        updated_no_imgs,
        renderer_version="diagram-design@2.6",
        workspace_root=tmp_path,
    )
    assert plan_missing["reusable"] == []
    assert [e["id"] for e in plan_missing["regenerate"]] == ["ERD-01", "ERD-02"]


def test_update_mode_manual_preservation_revision_append_and_destructive_draft_gate(
    tmp_path: Path,
) -> None:
    # Build a synthetic previous TKCSDL DOCX containing manual notes, revision v1.0, and tables
    prev_docx = tmp_path / "TKCSDL_v1.0.docx"
    doc = Document()
    doc.add_heading("Sanitized Commerce v1.0", level=1)
    doc.add_paragraph("MANUAL BUSINESS RATIONALE: Settlement runs nightly at 02:00 UTC.")

    rev_tbl = doc.add_table(rows=2, cols=3)
    rev_tbl.cell(0, 0).text = "Version"
    rev_tbl.cell(0, 1).text = "Date"
    rev_tbl.cell(0, 2).text = "Summary"
    rev_tbl.cell(1, 0).text = "1.0"
    rev_tbl.cell(1, 1).text = "2026-01-01"
    rev_tbl.cell(1, 2).text = "Initial release"

    doc.add_paragraph("Tables summary: {{tables_summary}}")
    doc.save(str(prev_docx))

    prev_sha = build_docx.compute_file_sha256(prev_docx)
    insp = build_docx.inspect_template(prev_docx)

    ir = _base_multi_module_ir()
    ir["metadata"]["version"] = "1.1"
    ir["revision_history"] = [
        {
            "change_date": "2026-12-07",
            "change_type": "M",
            "old_version": "1.0",
            "new_version": "1.1",
            "change_desc": "Added currency column to sales.orders",
        }
    ]
    # Add minimal literal summary covering all IR tables/columns/constraints/indexes/partitions
    summary_literal = (
        "customers tenant_id customer_id email tier uq_customers_email tier <> '' "
        "idx_customers_email orders order_id amount idx_orders_cust hash"
    )

    mapping: dict[str, Any] = {
        "mapping_version": "1.0.0",
        "template_content_sha256": prev_sha,
        "erd_policy": {"required": False, "status": "ready", "semantic_review_completed": True},
        "update_context": {
            "mode": "update",
            "previous_docx_path": str(prev_docx),
            "previous_docx_sha256": prev_sha,
            "baseline_complete": True,
            "confirmation": {
                "approval_reference": "synthetic test confirmation",
                "previous_docx_sha256": prev_sha,
                "proposed_ir_sha256": ir_utils.compute_content_hash(ir),
            },
            "preserved_manual_snippets": [
                "MANUAL BUSINESS RATIONALE: Settlement runs nightly at 02:00 UTC."
            ],
            "expected_revision_versions": ["1.0", "1.1"],
        },
        "operations": [
            {
                "id": "append-revision",
                "op": "populate_table_rows",
                "target": "tbl:0",
                "source": "revision_history",
                "template_row_index": -1,
                "preserve_existing_rows": True,
                "columns": [
                    {"col_index": 0, "source": "new_version"},
                    {"col_index": 1, "source": "change_date"},
                    {"col_index": 2, "source": "change_desc"},
                ],
            },
            {
                "id": "tables-summary",
                "op": "replace_paragraph_token",
                "target": "p:2",
                "token": "{{tables_summary}}",
                "literal": summary_literal,
            },
        ],
        "unresolved_mappings": [],
    }
    assert insp["summary"]["table_count"] == 1

    # Reject overwriting previous_docx
    with pytest.raises(build_docx.DocxBuildError, match="Refusing to overwrite"):
        build_docx.build_docx(ir, prev_docx, mapping, prev_docx, previous_docx_path=prev_docx)

    # Clean update: preserves v1.0 + appends v1.1 + preserves manual note -> ready_for_review!
    out_v11 = tmp_path / "TKCSDL_v1.1.docx"
    rep = build_docx.build_docx(ir, prev_docx, mapping, out_v11, previous_docx_path=prev_docx)
    assert not rep.passed  # A literal summary cannot replace per-table detail coverage.
    assert "DOCX-MISSING-COLUMN" in {e.code for e in rep.errors}
    assert rep.document_status == "draft"
    assert build_docx.compute_file_sha256(prev_docx) == prev_sha
    assert "previous_docx_integrity_sha256" in rep.checked_artifacts
    assert "manual_content_preservation" in rep.checked_artifacts
    assert "revision_history_versions" in rep.checked_artifacts

    out_doc = Document(str(out_v11))
    assert len(out_doc.tables[0].rows) == 3  # header + preserved 1.0 + appended 1.1
    assert out_doc.tables[0].cell(1, 0).text == "1.0"
    assert out_doc.tables[0].cell(2, 0).text == "1.1"

    # Unresolved destructive change in ir.diff MUST force draft status!
    ir_unresolved = copy.deepcopy(ir)
    ir_unresolved["diff"] = {
        "input_scope": "full",
        "unresolved_changes": [{"kind": "unconfirmed_table_deletion", "target": "legacy_table"}],
    }
    out_draft = tmp_path / "TKCSDL_v1.1_draft.docx"
    mapping["update_context"]["confirmation"]["proposed_ir_sha256"] = ir_utils.compute_content_hash(
        ir_unresolved
    )
    rep_draft = build_docx.build_docx(
        ir_unresolved, prev_docx, mapping, out_draft, previous_docx_path=prev_docx
    )
    assert not rep_draft.passed  # Summary-only document is still incomplete.
    assert rep_draft.document_status == "draft"
    assert "DOCX-UPDATE-UNRESOLVED" in {w.code for w in rep_draft.warnings}

    # AI-only confirmation_status='confirmed' with cleared unresolved_changes STILL fails
    # delivery gate when destructive change lacks explicit external approval evidence!
    ir_ai_confirmed = copy.deepcopy(ir)
    ir_ai_confirmed["diff"] = {
        "input_scope": "full",
        "changes": [
            {
                "change_id": "CHG-001",
                "target": "legacy_table",
                "category": "table_removed_candidate",
                "destructive": True,
                "confirmation_status": "confirmed",
            }
        ],
        "unresolved_changes": [],
    }
    out_unapproved = tmp_path / "TKCSDL_v1.1_unapproved.docx"
    mapping["update_context"]["confirmation"]["proposed_ir_sha256"] = ir_utils.compute_content_hash(
        ir_ai_confirmed
    )
    rep_unapproved = build_docx.build_docx(
        ir_ai_confirmed, prev_docx, mapping, out_unapproved, previous_docx_path=prev_docx
    )
    assert not rep_unapproved.passed
    assert rep_unapproved.document_status == "draft"
    assert "DOCX-UNAPPROVED-DESTRUCTIVE" in {e.code for e in rep_unapproved.errors}

    # Missing manual content triggers DOCX-MANUAL-CONTENT-LOST error!
    bad_map = copy.deepcopy(mapping)
    bad_map["update_context"]["preserved_manual_snippets"] = ["MISSING MANUAL PARAGRAPH"]
    rep_lost = build_docx.verify_docx(prev_docx, ir, bad_map, out_v11, previous_docx_path=prev_docx)
    assert not rep_lost.passed
    assert "DOCX-MANUAL-CONTENT-LOST" in {e.code for e in rep_lost.errors}

    # Previous DOCX with tracked changes (<w:ins>) is detected by inspect & forces draft
    tracked_docx = tmp_path / "tracked.docx"
    tdoc = Document(str(prev_docx))
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), "1")
    tdoc.paragraphs[1]._p.append(ins)
    tdoc.save(str(tracked_docx))
    t_insp = build_docx.inspect_template(tracked_docx)
    assert t_insp["summary"]["tracked_change_count"] == 1
    assert any("tracked_changes" in feat for feat in t_insp["unsupported_features"])


def test_diff_ir_cli_deterministic_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prev = _base_multi_module_ir()
    curr = copy.deepcopy(prev)
    curr["tables"][1]["columns"].append({"name": "currency", "data_type": "CHAR(3)"})

    prev_path = tmp_path / "prev.json"
    curr_path = tmp_path / "curr.json"
    out_a = tmp_path / "diff_a.json"
    out_b = tmp_path / "diff_b.json"
    ir_utils.save_json(prev, prev_path)
    ir_utils.save_json(curr, curr_path)

    for out in (out_a, out_b):
        monkeypatch.setattr(
            "sys.argv",
            [
                "diff_ir.py",
                "--previous",
                str(prev_path),
                "--current",
                str(curr_path),
                "--scope",
                "partial",
                "--output",
                str(out),
            ],
        )
        diff_ir.main()

    text_a = out_a.read_text(encoding="utf-8")
    text_b = out_b.read_text(encoding="utf-8")
    assert text_a == text_b
    parsed = json.loads(text_a)
    assert parsed["diff_version"] == "1.0.0"
    assert parsed["summary"]["total_changes"] == 1
    assert parsed["changes"][0]["change_id"] == "CHG-001"
    assert parsed["changes"][0]["category"] == "column_added"
