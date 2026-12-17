"""Tests for Checklist thiết kế CSDL rules (RCHK-*), data types, and logical-only FKs."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts import build_docx, export_drawio, ir_utils, qa_check


def _audit_cols() -> list[dict[str, Any]]:
    return [
        {
            "name": "created_date",
            "data_type": "DATETIME",
            "nullable": False,
            "description": "Record creation timestamp",
        },
        {
            "name": "last_modified_date",
            "data_type": "DATETIME",
            "nullable": False,
            "description": "Last modification timestamp",
        },
        {
            "name": "created_by",
            "data_type": "VARCHAR",
            "length": 50,
            "nullable": False,
            "description": "Creator username",
        },
        {
            "name": "last_modified_by",
            "data_type": "VARCHAR",
            "length": 50,
            "nullable": False,
            "description": "Last modifier username",
        },
    ]


def _compliant_ir() -> dict[str, Any]:
    return {
        "ir_version": "1.1.0",
        "target_dbms": "mysql",
        "target_dbms_version": "8.0",
        "design_context": {
            "standards_profile": "checklist",
            "logical_fk_only": True,
        },
        "metadata": {"system_name": "Checklist Pilot", "version": "1.0"},
        "tables": [
            {
                "name": "customer",
                "description": "Customer master entity",
                "columns": [
                    {
                        "name": "id",
                        "data_type": "UUID",
                        "is_pk": True,
                        "nullable": False,
                        "description": "Primary key",
                    },
                    {
                        "name": "code",
                        "data_type": "VARCHAR",
                        "length": 50,
                        "unique": True,
                        "nullable": False,
                        "description": "Business code",
                    },
                    {
                        "name": "birth_year",
                        "data_type": "SMALLINT",
                        "nullable": True,
                        "description": "Birth year",
                    },
                    {
                        "name": "active",
                        "data_type": "BOOLEAN",
                        "nullable": False,
                        "default": "true",
                        "description": "Whether customer is active",
                    },
                    {
                        "name": "salary_amount",
                        "data_type": "DECIMAL",
                        "precision": 19,
                        "scale": 4,
                        "nullable": True,
                        "description": "Monthly salary",
                    },
                    {
                        "name": "identity_number",
                        "data_type": "CHAR",
                        "length": 12,
                        "nullable": True,
                        "encrypted": True,
                        "encryption_note": "AES-256 encrypted at rest",
                        "description": "National ID number",
                    },
                    {
                        "name": "status",
                        "data_type": "ENUM",
                        "nullable": False,
                        "default": "ACTIVE",
                        "description": "Lifecycle status: ACTIVE, DELETED",
                    },
                    *_audit_cols(),
                ],
                "constraints": {
                    "primary_key": {"name": "pk_customer_id", "columns": ["id"]},
                },
                "indexes": [
                    {"name": "idx_code", "columns": ["code"], "unique": True},
                ],
            },
            {
                "name": "order_history",
                "description": "Order change history log",
                "columns": [
                    {
                        "name": "id",
                        "data_type": "UUID",
                        "is_pk": True,
                        "nullable": False,
                        "description": "Primary key",
                    },
                    {
                        "name": "customer_id",
                        "data_type": "UUID",
                        "is_fk": True,
                        "nullable": False,
                        "fk_ref": {"table": "customer", "column": "id", "logical_only": True},
                        "description": "Customer reference",
                    },
                    {
                        "name": "changed_at",
                        "data_type": "DATETIME",
                        "nullable": False,
                        "description": "Change timestamp",
                    },
                    {
                        "name": "notes",
                        "data_type": "MEDIUMTEXT",
                        "nullable": True,
                        "description": "Detailed change note",
                    },
                    {
                        "name": "attempt_count",
                        "data_type": "TINYINT UNSIGNED",
                        "nullable": False,
                        "description": "Retry counter",
                    },
                    {
                        "name": "status",
                        "data_type": "ENUM",
                        "nullable": False,
                        "default": "ACTIVE",
                        "description": "Lifecycle status: ACTIVE, DELETED",
                    },
                    *_audit_cols(),
                ],
                "constraints": {
                    "primary_key": {"name": "pk_order_history_id", "columns": ["id"]},
                    "foreign_keys": [
                        {
                            "name": "fk_order_history_customer_id",
                            "columns": ["customer_id"],
                            "ref_table": "customer",
                            "ref_columns": ["id"],
                            "cardinality": "1-n",
                            "logical_only": True,
                        }
                    ],
                },
                "indexes": [
                    {"name": "idx_customer_id", "columns": ["customer_id"]},
                ],
                "partition": {
                    "strategy": "range",
                    "key_columns": ["created_date"],
                    "granularity": "monthly",
                },
            },
        ],
    }


def test_compliant_checklist_ir_passes_and_supports_logical_fk_drawio_and_docx() -> None:
    ir = _compliant_ir()
    ir_utils.validate_ir_schema(ir)
    report = qa_check.evaluate_qa(ir, stage="design", check_checklist=True)
    assert report.passed, [e.format_line() for e in report.errors]
    assert "checklist_standards" in report.checked_artifacts

    fk_summary = build_docx._format_fk_summary(ir["tables"][1])
    assert fk_summary == "customer_id -> customer.id [logic - không FK constraint]"

    drawio_xml = export_drawio.build_drawio_xml(ir)
    assert "Logic (No FK)" in drawio_xml
    assert "dashed=1;dashPattern=6 4;" in drawio_xml


def test_checklist_rejects_naming_audit_status_index_fk_type_and_partition_violations() -> None:
    bad = copy.deepcopy(_compliant_ir())
    cust = bad["tables"][0]
    cust["name"] = "reward_data"  # vague 'data'
    cust["description"] = ""  # missing table desc
    cust["columns"][0]["data_type"] = "BIGINT"  # non-UUID PK
    cust["columns"][1]["name"] = "reward_data_code"  # repeats table prefix
    cust["columns"][2]["data_type"] = "INT"  # year should be SMALLINT
    cust["columns"][3]["name"] = "is_active"  # boolean is_ prefix
    cust["columns"][4]["data_type"] = "DECIMAL(10,2)"  # monetary != DECIMAL(19,4)
    cust["columns"].append(
        {"name": "user", "data_type": "VARCHAR", "description": "SQL keyword + unbounded"}
    )
    cust["columns"].append(
        {"name": "is_deleted", "data_type": "BOOLEAN", "description": "Legacy soft delete"}
    )
    cust["columns"].append(
        {
            "name": "very_long_column_name_exceeding_thirty_chars",
            "data_type": "INT",
            "description": "too long",
        }
    )
    # Remove status & audit created_by
    cust["columns"] = [c for c in cust["columns"] if c["name"] not in {"status", "created_by"}]
    cust["indexes"] = [
        {"name": "idx_bad_comp", "columns": ["birth_year", "is_active"]},
        {"name": "idx_is_active", "columns": ["is_active"]},
    ]

    hist = bad["tables"][1]
    hist["columns"][2]["name"] = "changed_date"  # DATETIME ending in _date
    hist["constraints"]["foreign_keys"][0]["logical_only"] = False
    hist["constraints"]["foreign_keys"][0]["ref_table"] = "reward_data"
    hist["columns"][1]["fk_ref"]["table"] = "reward_data"
    hist["columns"][1]["fk_ref"]["logical_only"] = False
    hist["indexes"] = []  # missing idx_customer_id
    hist["partition"] = None  # missing partition on _history

    issues = qa_check.evaluate_checklist(bad)
    codes = {i.code for i in issues}
    assert {
        "RCHK-NAME-VAGUE",
        "RCHK-DESCRIPTION",
        "RCHK-PK-CONVENTION",
        "RCHK-COL-TABLE-PREFIX",
        "RCHK-COL-BOOLEAN-PREFIX",
        "RCHK-COL-DATETIME-NAME",
        "RCHK-NAME-KEYWORD",
        "RCHK-NAME-LENGTH",
        "RCHK-TYPE-BOUND",
        "RCHK-TABLE-STATUS",
        "RCHK-TABLE-AUDIT",
        "RCHK-INDEX-COMPOSITE",
        "RCHK-INDEX-LOW-CARDINALITY",
        "RCHK-FK-NO-PHYSICAL",
        "RCHK-FK-INDEX",
        "RCHK-PARTITION-HISTORY",
    } <= codes


def test_qa_cli_checklist_flag(tmp_path: Path) -> None:
    ir = _compliant_ir()
    del ir["tables"][0]["columns"][6]  # drop status
    ir_path = tmp_path / "ir.json"
    ir_path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(Path(qa_check.__file__)),
            "--ir",
            str(ir_path),
            "--checklist",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert any(e["code"] == "RCHK-TABLE-STATUS" for e in payload["errors"])


def test_checklist_mode_applies_input_adjustments_without_reasking() -> None:
    ir = _compliant_ir()
    # Raw BA Sheet had unbounded VARCHAR, INT year, unbounded DECIMAL, and nullable=True on PK
    cols = {col["name"]: col for col in ir["tables"][0]["columns"]}
    cols["id"]["input_data_type"] = "BIGINT"
    cols["id"]["input_nullable"] = True
    cols["code"]["input_data_type"] = "VARCHAR"
    cols["salary_amount"]["input_data_type"] = "DECIMAL"
    cols["birth_year"]["input_data_type"] = "INT"

    report = qa_check.evaluate_qa(ir, stage="design", check_checklist=True)
    assert report.passed, report.errors
    assert not any(
        e.code in {"QA-INPUT-ADJUSTMENT", "QA-INPUT-BOUND-FABRICATED"} for e in report.errors
    )
    warn_codes = {w.code for w in report.warnings}
    assert "QA-CHECKLIST-INPUT-ADJUSTED" in warn_codes

