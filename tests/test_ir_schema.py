"""Behavioral tests for IR schema validation, utilities, and deterministic structural QA."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from scripts import ir_utils, qa_check

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "sample_ir.json"


def _minimal_ir(tables: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    ir: dict[str, Any] = {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "metadata": {"system_name": "Test System", "version": "1.0"},
        "tables": tables,
    }
    ir.update(extra)
    return ir


def _codes(issues: list[qa_check.QAIssue]) -> set[str]:
    return {issue.code for issue in issues}


def test_valid_sample_ir_passes_design_and_delivery_qa() -> None:
    ir = ir_utils.load_json(FIXTURE_PATH)
    ir_utils.validate_ir_schema(ir)

    design_report = qa_check.evaluate_qa(ir, stage="design")
    assert design_report.passed
    assert design_report.errors == []
    assert "ir_schema" in design_report.checked_artifacts
    assert "ir_structure" in design_report.checked_artifacts
    assert "erd_metadata" in design_report.checked_artifacts
    assert any("docx_artifact" in item for item in design_report.not_checked)

    delivery_report = qa_check.evaluate_qa(ir, stage="delivery")
    assert delivery_report.passed
    assert qa_check.run_qa_checks(ir, stage="delivery") == []


def test_invalid_ir_schema_is_rejected() -> None:
    invalid_missing_tables: dict[str, Any] = {
        "ir_version": "1.1.0",
        "metadata": {"system_name": "Missing Tables", "version": "1.0"},
    }
    report = qa_check.evaluate_qa(invalid_missing_tables)
    assert not report.passed
    assert "QA-SCHEMA" in _codes(report.errors)

    invalid_dbms = _minimal_ir([], target_dbms="invalid_dbms")
    report_dbms = qa_check.evaluate_qa(invalid_dbms)
    assert not report_dbms.passed
    assert "QA-SCHEMA" in _codes(report_dbms.errors)


def test_missing_primary_key_fails_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "audit_events",
                "columns": [
                    {"name": "event_type", "data_type": "VARCHAR(50)", "is_pk": False},
                ],
            }
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    assert "QA-PK" in _codes(report.errors)


def test_broken_foreign_key_missing_table_column_and_ref() -> None:
    ir = _minimal_ir(
        [
            {
                "schema": "public",
                "name": "parent",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                ],
            },
            {
                "schema": "public",
                "name": "child",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "missing_tbl_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "fk_ref": {"schema": "public", "table": "ghost", "column": "id"},
                    },
                    {
                        "name": "missing_col_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "fk_ref": {"schema": "public", "table": "parent", "column": "no_such_col"},
                    },
                    {
                        "name": "missing_ref_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                    },
                ],
            },
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    error_codes = _codes(report.errors)
    assert "QA-FK-TARGET" in error_codes
    assert "QA-FK-REF" in error_codes
    assert len([e for e in report.errors if e.code == "QA-FK-TARGET"]) == 2


def test_duplicate_table_identifiers_fail_qa() -> None:
    table_def = {
        "schema": "sales",
        "name": "invoices",
        "columns": [{"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False}],
    }
    ir = _minimal_ir([table_def, copy.deepcopy(table_def)])
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    assert "QA-DUP-TABLE" in _codes(report.errors)


def test_duplicate_column_names_fail_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "products",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "sku", "data_type": "VARCHAR(50)"},
                    {"name": "sku", "data_type": "VARCHAR(50)"},
                ],
            }
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    assert "QA-DUP-COL" in _codes(report.errors)


def test_fk_referencing_non_unique_target_column_fails_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "schema": "public",
                "name": "customers",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "display_name", "data_type": "VARCHAR(100)", "unique": False},
                ],
            },
            {
                "schema": "public",
                "name": "orders",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "customer_name",
                        "data_type": "VARCHAR(100)",
                        "is_fk": True,
                        "fk_ref": {
                            "schema": "public",
                            "table": "customers",
                            "column": "display_name",
                        },
                    },
                ],
            },
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    assert "QA-FK-TARGET-KEY" in _codes(report.errors)


def test_fk_referencing_unique_target_key_passes_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "schema": "public",
                "name": "customers",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "code", "data_type": "VARCHAR(50)", "unique": True, "nullable": False},
                ],
            },
            {
                "schema": "public",
                "name": "orders",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "customer_code",
                        "data_type": "VARCHAR(50)",
                        "is_fk": True,
                        "fk_ref": {"schema": "public", "table": "customers", "column": "code"},
                    },
                ],
            },
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert report.passed


def test_composite_key_valid_and_inconsistent_cases() -> None:
    valid_ir = _minimal_ir(
        [
            {
                "name": "tenant_users",
                "columns": [
                    {"name": "tenant_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "user_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                ],
                "constraints": {
                    "primary_key": {"name": "pk_tenant_users", "columns": ["tenant_id", "user_id"]}
                },
            },
            {
                "name": "user_sessions",
                "columns": [
                    {"name": "session_id", "data_type": "UUID", "is_pk": True, "nullable": False},
                    {"name": "tenant_id", "data_type": "BIGINT", "is_fk": True, "nullable": False},
                    {"name": "user_id", "data_type": "BIGINT", "is_fk": True, "nullable": False},
                ],
                "constraints": {
                    "primary_key": {"name": "pk_user_sessions", "columns": ["session_id"]},
                    "foreign_keys": [
                        {
                            "name": "fk_sessions_tenant_user",
                            "columns": ["tenant_id", "user_id"],
                            "ref_table": "tenant_users",
                            "ref_columns": ["tenant_id", "user_id"],
                        }
                    ],
                },
            },
        ]
    )
    assert qa_check.evaluate_qa(valid_ir).passed

    # Inconsistent composite PK (column flag disagrees with table-level primary_key)
    bad_pk_ir = copy.deepcopy(valid_ir)
    bad_pk_ir["tables"][0]["columns"][1]["is_pk"] = False
    bad_pk_report = qa_check.evaluate_qa(bad_pk_ir)
    assert not bad_pk_report.passed
    assert "QA-PK-CONSISTENCY" in _codes(bad_pk_report.errors)

    # Inconsistent composite FK (column count mismatch)
    bad_fk_len_ir = copy.deepcopy(valid_ir)
    bad_fk_len_ir["tables"][1]["constraints"]["foreign_keys"][0]["ref_columns"] = ["tenant_id"]
    bad_fk_len_report = qa_check.evaluate_qa(bad_fk_len_ir)
    assert not bad_fk_len_report.passed
    assert "QA-FK-COMPOSITE" in _codes(bad_fk_len_report.errors)

    # Single-column FK referencing only one column of a composite PK (not a valid target key)
    partial_pk_ref_ir = copy.deepcopy(valid_ir)
    partial_pk_ref_ir["tables"][1]["constraints"]["foreign_keys"] = [
        {
            "name": "fk_sessions_tenant_only",
            "columns": ["tenant_id"],
            "ref_table": "tenant_users",
            "ref_columns": ["tenant_id"],
        }
    ]
    partial_report = qa_check.evaluate_qa(partial_pk_ref_ir)
    assert not partial_report.passed
    assert "QA-FK-TARGET-KEY" in _codes(partial_report.errors)


def test_fk_type_compatibility_checks() -> None:
    # Compatible aliases: BIGSERIAL PK referenced by BIGINT FK
    compat_ir = _minimal_ir(
        [
            {
                "name": "accounts",
                "columns": [
                    {"name": "id", "data_type": "BIGSERIAL", "is_pk": True, "nullable": False},
                ],
            },
            {
                "name": "ledger",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "account_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "fk_ref": {"table": "accounts", "column": "id"},
                    },
                ],
            },
        ]
    )
    assert qa_check.evaluate_qa(compat_ir).passed

    # Incompatible types: BIGINT vs VARCHAR(50)
    incompat_ir = copy.deepcopy(compat_ir)
    incompat_ir["tables"][1]["columns"][1]["data_type"] = "VARCHAR(50)"
    incompat_report = qa_check.evaluate_qa(incompat_ir)
    assert not incompat_report.passed
    assert "QA-FK-TYPE" in _codes(incompat_report.errors)


def test_invalid_index_and_partition_column_references_fail_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "events",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "created_at", "data_type": "TIMESTAMPTZ", "nullable": False},
                ],
                "indexes": [
                    {"name": "idx_events_bad", "columns": ["nonexistent_col"]},
                ],
                "partition": {
                    "strategy": "range",
                    "key_columns": ["missing_part_col"],
                    "granularity": "monthly",
                },
            }
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    error_codes = _codes(report.errors)
    assert "QA-INDEX-COL" in error_codes
    assert "QA-PARTITION-COL" in error_codes


def test_invalid_constraint_and_functional_dependency_references_fail_qa() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "amount", "data_type": "NUMERIC(18,2)", "nullable": False},
                ],
                "constraints": {
                    "unique_constraints": [{"name": "uq_bad", "columns": ["missing_uq_col"]}],
                    "check_constraints": [
                        {
                            "name": "chk_amount",
                            "columns": ["missing_chk_col"],
                            "expression": "amount >= 0",
                        }
                    ],
                },
                "functional_dependencies": [
                    {"determinant": ["id"], "dependent": ["missing_dep_col"]}
                ],
            }
        ]
    )
    report = qa_check.evaluate_qa(ir)
    assert not report.passed
    error_codes = _codes(report.errors)
    assert "QA-CONSTRAINT-COL" in error_codes
    assert "QA-FD-COL" in error_codes


def test_design_stage_allows_absent_erds_while_delivery_stage_requires_them() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "users",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                ],
            }
        ]
    )
    design_report = qa_check.evaluate_qa(ir, stage="design")
    assert design_report.passed
    assert any("erd_metadata" in item for item in design_report.not_checked)

    delivery_report = qa_check.evaluate_qa(ir, stage="delivery")
    assert not delivery_report.passed
    assert "QA-ERD-MISSING" in _codes(delivery_report.errors)


def test_unknown_dbms_and_unset_schema_do_not_assume_postgresql_or_public() -> None:
    ir = _minimal_ir(
        [
            {
                "name": "items",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                ],
            }
        ],
        target_dbms="unknown",
    )
    assert ir_utils.table_key(ir["tables"][0]) == "items"

    report = qa_check.evaluate_qa(ir, stage="design")
    assert report.passed
    assert "QA-DBMS-UNKNOWN" in _codes(report.warnings)


def test_compute_content_hash_is_deterministic_and_sensitive_to_changes() -> None:
    payload_a = {"b": [1, 2], "a": {"y": True, "x": "Tiếng Việt"}}
    payload_b = {"a": {"x": "Tiếng Việt", "y": True}, "b": [1, 2]}
    payload_c = {"a": {"x": "Tiếng Việt", "y": False}, "b": [1, 2]}

    hash_a = ir_utils.compute_content_hash(payload_a)
    hash_b = ir_utils.compute_content_hash(payload_b)
    hash_c = ir_utils.compute_content_hash(payload_c)

    assert len(hash_a) == 64
    assert hash_a == hash_b
    assert hash_a != hash_c


def test_qa_cli_runs_against_sample_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "sys.argv",
        ["qa_check.py", "--ir", str(FIXTURE_PATH), "--stage", "delivery"],
    )
    qa_check.main()


def test_conflicting_column_and_table_fk_fails_and_v1_ir_stays_compatible() -> None:
    # Conflicting column fk_ref vs constraints.foreign_keys
    conflict_ir = _minimal_ir(
        [
            {
                "name": "a",
                "columns": [{"name": "id", "data_type": "BIGINT", "is_pk": True}],
            },
            {
                "name": "b",
                "columns": [{"name": "id", "data_type": "BIGINT", "is_pk": True}],
            },
            {
                "name": "c",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True},
                    {
                        "name": "ref_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "fk_ref": {"table": "a", "column": "id"},
                    },
                ],
                "constraints": {
                    "foreign_keys": [
                        {
                            "name": "fk_c_b",
                            "columns": ["ref_id"],
                            "ref_table": "b",
                            "ref_columns": ["id"],
                        }
                    ]
                },
            },
        ]
    )
    conflict_report = qa_check.evaluate_qa(conflict_ir)
    assert not conflict_report.passed
    assert "QA-FK-CONSISTENCY" in _codes(conflict_report.errors)

    # Backward compatibility with IR v1.0.0 shape (no constraints/sources/status)
    v1_ir: dict[str, Any] = {
        "ir_version": "1.0.0",
        "target_dbms": "postgresql",
        "metadata": {"system_name": "Legacy", "version": "1.0"},
        "tables": [
            {
                "schema": "public",
                "name": "parent",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False}
                ],
            },
            {
                "schema": "public",
                "name": "child",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "parent_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "fk_ref": {"schema": "public", "table": "parent", "column": "id"},
                    },
                ],
            },
        ],
    }
    assert qa_check.evaluate_qa(v1_ir, stage="design").passed
