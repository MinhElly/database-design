"""Deterministic structural QA checks for TKCSDL IR JSON.

Covers schema validity, identifier uniqueness, key/constraint consistency,
referential integrity, determinable FK type compatibility, index/partition column
references, and stage-aware artifact checks.

Does NOT attempt to prove 3NF normalization or optimal physical performance,
and does NOT validate external DOCX or rendered ERD image files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

import jsonschema

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import (  # noqa: E402
    DEFAULT_SCHEMA_PATH,
    compute_erd_fingerprint,
    extract_table_foreign_keys,
    extract_table_pk_columns,
    format_table_ref,
    is_safe_workspace_path,
    load_json,
    resolve_workspace_path,
    sql_data_type,
    table_key,
)

Stage = Literal["design", "delivery"]

_TYPE_RE = re.compile(r"^\s*([a-zA-Z][a-zA-Z0-9_ ]*?)\s*(?:\(([^)]*)\))?\s*$")

_TYPE_ALIASES: dict[str, str] = {
    "int": "integer",
    "int4": "integer",
    "integer": "integer",
    "serial": "integer",
    "serial4": "integer",
    "bigint": "bigint",
    "int8": "bigint",
    "bigserial": "bigint",
    "serial8": "bigint",
    "smallint": "smallint",
    "int2": "smallint",
    "smallserial": "smallint",
    "serial2": "smallint",
    "tinyint": "tinyint",
    "mediumint": "mediumint",
    "int3": "mediumint",
    "varchar": "varchar",
    "character varying": "varchar",
    "nvarchar": "nvarchar",
    "varchar2": "varchar",
    "nvarchar2": "nvarchar",
    "char": "char",
    "character": "char",
    "nchar": "nchar",
    "tinytext": "tinytext",
    "text": "text",
    "mediumtext": "mediumtext",
    "longtext": "longtext",
    "clob": "text",
    "enum": "enum",
    "decimal": "decimal",
    "numeric": "decimal",
    "number": "decimal",
    "bool": "boolean",
    "boolean": "boolean",
    "bit": "boolean",
    "uuid": "uuid",
    "uniqueidentifier": "uuid",
    "date": "date",
    "timestamp": "timestamp",
    "timestamp without time zone": "timestamp",
    "datetime": "timestamp",
    "datetime2": "timestamp",
    "timestamptz": "timestamptz",
    "timestamp with time zone": "timestamptz",
    "float": "float",
    "float4": "float",
    "real": "float",
    "double": "double",
    "double precision": "double",
    "float8": "double",
    "json": "json",
    "jsonb": "jsonb",
    "bytea": "binary",
    "blob": "binary",
    "varbinary": "binary",
}


@dataclass(frozen=True)
class QAIssue:
    """Single deterministic structural QA error or warning."""

    code: str
    severity: Literal["error", "warning"]
    target: str
    message: str

    def format_line(self) -> str:
        return f"[{self.code}] ({self.severity}) {self.target}: {self.message}"


@dataclass
class QAReport:
    """Structured result of deterministic IR QA checks."""

    stage: Stage
    errors: list[QAIssue] = field(default_factory=list)
    warnings: list[QAIssue] = field(default_factory=list)
    checked_artifacts: list[str] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0

    def add_error(self, code: str, target: str, message: str) -> None:
        self.errors.append(QAIssue(code=code, severity="error", target=target, message=message))

    def add_warning(self, code: str, target: str, message: str) -> None:
        self.warnings.append(QAIssue(code=code, severity="warning", target=target, message=message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "passed": self.passed,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "checked_artifacts": self.checked_artifacts,
            "not_checked": self.not_checked,
            "errors": [asdict(item) for item in self.errors],
            "warnings": [asdict(item) for item in self.warnings],
        }


def _parse_raw_sql_type(raw_type: str) -> tuple[str | None, tuple[str, ...]]:
    """Split a SQL type string into normalized raw base name and parameter tuple."""
    cleaned = " ".join(raw_type.strip().lower().split())
    match = _TYPE_RE.match(cleaned)
    if not match:
        return None, ()
    base_raw = " ".join(match.group(1).split())
    params_raw = match.group(2)
    if params_raw is None or not params_raw.strip():
        return base_raw, ()
    params = tuple(p.strip() for p in params_raw.split(",") if p.strip())
    return base_raw, params


def _is_adding_missing_bounds(input_type: str, designed_type: str) -> bool:
    """Return True when designed_type only supplies missing parameters on the same BA base type."""
    in_base, in_params = _parse_raw_sql_type(input_type)
    out_base, out_params = _parse_raw_sql_type(designed_type)
    return bool(in_base and in_base == out_base and not in_params and out_params)


def _normalize_sql_type(raw_type: str) -> tuple[str | None, tuple[str, ...]]:
    """Parse and normalize a SQL data type into (canonical_base, params).

    Returns (None, ()) if the type is not recognized as a known standard SQL type.
    """
    cleaned = " ".join(raw_type.strip().lower().split())
    # Strip unsigned/signed modifiers used in MySQL-like syntax while keeping base type.
    cleaned = re.sub(r"\s+(unsigned|signed)\b", "", cleaned)
    match = _TYPE_RE.match(cleaned)
    if not match:
        return None, ()
    base_raw = " ".join(match.group(1).split())
    params_raw = match.group(2)
    canonical = _TYPE_ALIASES.get(base_raw)
    if canonical is None:
        return None, ()
    if params_raw is None or not params_raw.strip():
        return canonical, ()
    params = tuple(p.strip() for p in params_raw.split(",") if p.strip())
    return canonical, params


def _check_type_compatibility(
    source_type: str,
    target_type: str,
) -> tuple[Literal["ok", "error", "warning"], str]:
    """Compare source FK type and referenced key type when determinable."""
    src_norm = " ".join(source_type.strip().lower().split())
    tgt_norm = " ".join(target_type.strip().lower().split())
    if src_norm == tgt_norm:
        return "ok", ""

    src_base, src_params = _normalize_sql_type(source_type)
    tgt_base, tgt_params = _normalize_sql_type(target_type)

    if src_base is None or tgt_base is None:
        return (
            "warning",
            f"Cannot deterministically verify type compatibility between "
            f"'{source_type}' and '{target_type}'.",
        )

    if bool(re.search(r"\bunsigned\b", src_norm)) != bool(re.search(r"\bunsigned\b", tgt_norm)):
        return "error", f"FK signedness differs: '{source_type}' vs '{target_type}'."

    if src_base != tgt_base:
        return (
            "error",
            f"Incompatible FK/referenced column types: '{source_type}' vs '{target_type}'.",
        )

    if src_params and tgt_params and src_params != tgt_params:
        return (
            "error",
            f"Mismatched FK/referenced column type parameters: '{source_type}' vs '{target_type}'.",
        )

    if bool(src_params) != bool(tgt_params):
        return (
            "warning",
            f"Partially specified FK/referenced column type parameters: "
            f"'{source_type}' vs '{target_type}'.",
        )

    return "ok", ""


_effective_pk_columns = extract_table_pk_columns


def _candidate_key_sets(table: dict[str, Any]) -> set[frozenset[str]]:
    """Collect valid target candidate key column sets (PK, unique columns/constraints/indexes)."""
    keys: set[frozenset[str]] = set()
    pk_cols = _effective_pk_columns(table)
    if pk_cols:
        keys.add(frozenset(pk_cols))

    for col in table.get("columns", []):
        if col.get("unique") is True:
            keys.add(frozenset([col["name"]]))

    constraints = table.get("constraints") or {}
    for uc in constraints.get("unique_constraints") or []:
        uc_cols = uc.get("columns") or []
        if uc_cols and len(uc_cols) == len(set(uc_cols)):
            keys.add(frozenset(uc_cols))

    for idx in table.get("indexes") or []:
        if idx.get("unique") is True and not idx.get("where"):
            idx_cols = idx.get("columns") or []
            if idx_cols and len(idx_cols) == len(set(idx_cols)):
                keys.add(frozenset(idx_cols))

    return keys


def _find_duplicates(items: list[str]) -> list[str]:
    seen: set[str] = set()
    dups: list[str] = []
    for item in items:
        if item in seen and item not in dups:
            dups.append(item)
        seen.add(item)
    return dups


def _validate_table_structure(
    tkey: str,
    table: dict[str, Any],
    report: QAReport,
) -> dict[str, dict[str, Any]]:
    """Validate columns, PKs, constraints, functional dependencies, indexes, and partitions."""
    columns_by_name: dict[str, dict[str, Any]] = {}
    lower_names: dict[str, str] = {}

    for col in table.get("columns", []):
        cname = col["name"]
        if cname in columns_by_name:
            report.add_error(
                "QA-DUP-COL",
                f"{tkey}.{cname}",
                f"Duplicate column name '{cname}' in table '{tkey}'.",
            )
            continue
        clower = cname.lower()
        if clower in lower_names:
            report.add_warning(
                "QA-DUP-COL-CASE",
                f"{tkey}.{cname}",
                f"Column '{cname}' collides case-insensitively with '{lower_names[clower]}'.",
            )
        else:
            lower_names[clower] = cname
        columns_by_name[cname] = col

    constraints = table.get("constraints") or {}

    # Primary key presence and consistency
    col_pk_names = [c["name"] for c in table.get("columns", []) if c.get("is_pk")]
    pk_constraint = constraints.get("primary_key")
    pk_constraint_cols: list[str] = []
    if isinstance(pk_constraint, dict):
        pk_constraint_cols = list(pk_constraint.get("columns") or [])
        for dup in _find_duplicates(pk_constraint_cols):
            report.add_error(
                "QA-PK-CONSISTENCY",
                tkey,
                f"Duplicate column '{dup}' in table-level primary_key constraint.",
            )
        for cname in pk_constraint_cols:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-CONSTRAINT-COL",
                    tkey,
                    f"primary_key constraint references missing column '{cname}'.",
                )
        if col_pk_names and set(col_pk_names) != set(pk_constraint_cols):
            report.add_error(
                "QA-PK-CONSISTENCY",
                tkey,
                f"Column-level is_pk {sorted(set(col_pk_names))} disagrees with "
                f"constraints.primary_key {pk_constraint_cols}.",
            )

    effective_pk = _effective_pk_columns(table)
    if not effective_pk:
        report.add_error("QA-PK", tkey, f"Table '{tkey}' has no declared primary key.")
    else:
        for pk_col in effective_pk:
            col_obj = columns_by_name.get(pk_col)
            if col_obj is not None and col_obj.get("nullable") is True:
                report.add_error(
                    "QA-PK-NULLABLE",
                    f"{tkey}.{pk_col}",
                    f"Primary key column '{pk_col}' is explicitly marked nullable=true.",
                )

    # Unique constraints
    for uc_idx, uc in enumerate(constraints.get("unique_constraints") or []):
        uc_label = uc.get("name") or f"unique_constraints[{uc_idx}]"
        uc_cols = list(uc.get("columns") or [])
        for dup in _find_duplicates(uc_cols):
            report.add_error(
                "QA-UQ-CONSISTENCY",
                f"{tkey}.{uc_label}",
                f"Duplicate column '{dup}' in unique constraint '{uc_label}'.",
            )
        for cname in uc_cols:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-CONSTRAINT-COL",
                    f"{tkey}.{uc_label}",
                    f"Unique constraint '{uc_label}' references missing column '{cname}'.",
                )

    # Check constraints
    for chk_idx, chk in enumerate(constraints.get("check_constraints") or []):
        chk_label = chk.get("name") or f"check_constraints[{chk_idx}]"
        for cname in chk.get("columns") or []:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-CONSTRAINT-COL",
                    f"{tkey}.{chk_label}",
                    f"Check constraint '{chk_label}' references missing column '{cname}'.",
                )

    # Functional dependencies
    for fd_idx, fd in enumerate(table.get("functional_dependencies") or []):
        fd_target = f"{tkey}.functional_dependencies[{fd_idx}]"
        for cname in fd.get("determinant") or []:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-FD-COL",
                    fd_target,
                    f"Functional dependency determinant references missing column '{cname}'.",
                )
        for cname in fd.get("dependent") or []:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-FD-COL",
                    fd_target,
                    f"Functional dependency dependent references missing column '{cname}'.",
                )

    # Indexes
    seen_index_names: set[str] = set()
    for idx in table.get("indexes") or []:
        idx_name = idx["name"]
        if idx_name in seen_index_names:
            report.add_warning(
                "QA-INDEX-DUP-NAME",
                f"{tkey}.{idx_name}",
                f"Duplicate index name '{idx_name}' on table '{tkey}'.",
            )
        seen_index_names.add(idx_name)
        idx_cols = list(idx.get("columns") or [])
        for dup in _find_duplicates(idx_cols):
            report.add_error(
                "QA-INDEX-DUP-COL",
                f"{tkey}.{idx_name}",
                f"Duplicate column '{dup}' in index '{idx_name}'.",
            )
        for cname in idx_cols:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-INDEX-COL",
                    f"{tkey}.{idx_name}",
                    f"Index '{idx_name}' references missing column '{cname}'.",
                )

    # Partition key existence
    partition = table.get("partition")
    if isinstance(partition, dict):
        part_cols = list(partition.get("key_columns") or [])
        strategy = partition.get("strategy")
        if not part_cols and strategy != "unknown":
            report.add_error(
                "QA-PARTITION-KEY",
                tkey,
                f"Partition definition (strategy='{strategy}') is missing key_columns.",
            )
        for dup in _find_duplicates(part_cols):
            report.add_error(
                "QA-PARTITION-DUP-COL",
                tkey,
                f"Duplicate column '{dup}' in partition.key_columns.",
            )
        for cname in part_cols:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-PARTITION-COL",
                    tkey,
                    f"Partition key references missing column '{cname}'.",
                )

    return columns_by_name


def _validate_foreign_keys(
    tkey: str,
    table: dict[str, Any],
    columns_by_name: dict[str, dict[str, Any]],
    tables_by_key: dict[str, dict[str, Any]],
    table_columns_map: dict[str, dict[str, dict[str, Any]]],
    candidate_keys_map: dict[str, set[frozenset[str]]],
    report: QAReport,
) -> None:
    """Validate table-level and column-level foreign keys, target keys, and type compatibility."""
    constraints = table.get("constraints") or {}
    table_fks = list(constraints.get("foreign_keys") or [])

    # Track columns covered by table-level FKs to detect contradictions or missing fk_ref.
    covered_by_table_fk: dict[str, list[tuple[str, str]]] = {}

    for fk_idx, fk in enumerate(table_fks):
        fk_label = fk.get("name") or f"foreign_keys[{fk_idx}]"
        fk_target = f"{tkey}.{fk_label}"
        src_cols = list(fk.get("columns") or [])
        ref_cols = list(fk.get("ref_columns") or [])
        ref_tkey = format_table_ref(fk.get("ref_schema"), fk["ref_table"])

        for dup in _find_duplicates(src_cols):
            report.add_error(
                "QA-FK-COMPOSITE",
                fk_target,
                f"Duplicate source column '{dup}' in foreign key '{fk_label}'.",
            )
        for dup in _find_duplicates(ref_cols):
            report.add_error(
                "QA-FK-COMPOSITE",
                fk_target,
                f"Duplicate referenced column '{dup}' in foreign key '{fk_label}'.",
            )

        missing_src = False
        for cname in src_cols:
            if cname not in columns_by_name:
                report.add_error(
                    "QA-CONSTRAINT-COL",
                    fk_target,
                    f"Foreign key '{fk_label}' references missing source column '{cname}'.",
                )
                missing_src = True

        if len(src_cols) != len(ref_cols):
            report.add_error(
                "QA-FK-COMPOSITE",
                fk_target,
                f"Foreign key '{fk_label}' has {len(src_cols)} source columns "
                f"but {len(ref_cols)} referenced columns.",
            )
            continue

        for src_col, ref_col in zip(src_cols, ref_cols, strict=True):
            covered_by_table_fk.setdefault(src_col, []).append((ref_tkey, ref_col))

        if missing_src:
            continue

        _validate_fk_reference(
            fk_target=fk_target,
            src_cols=src_cols,
            ref_tkey=ref_tkey,
            ref_cols=ref_cols,
            columns_by_name=columns_by_name,
            tables_by_key=tables_by_key,
            table_columns_map=table_columns_map,
            candidate_keys_map=candidate_keys_map,
            report=report,
        )

    # Validate column-level is_fk / fk_ref and consistency with table-level FKs
    for col in table.get("columns", []):
        cname = col["name"]
        col_target = f"{tkey}.{cname}"
        is_fk = col.get("is_fk")
        fk_ref = col.get("fk_ref")

        if fk_ref is not None and is_fk is False:
            report.add_error(
                "QA-FK-CONSISTENCY",
                col_target,
                f"Column '{cname}' defines fk_ref while explicitly setting is_fk=false.",
            )

        if is_fk and not fk_ref:
            if cname not in covered_by_table_fk:
                report.add_error(
                    "QA-FK-REF",
                    col_target,
                    f"Column '{cname}' has is_fk=true without fk_ref or table-level foreign_keys.",
                )
            continue

        if not fk_ref:
            continue

        ref_tkey = format_table_ref(fk_ref.get("schema"), fk_ref["table"])
        ref_col = fk_ref["column"]

        single_fks = [fk for fk in table_fks if fk.get("columns") == [cname]]
        if single_fks and not any(
            format_table_ref(fk.get("ref_schema"), fk["ref_table"]) == ref_tkey
            and fk.get("ref_columns") == [ref_col]
            for fk in single_fks
        ):
            report.add_error(
                "QA-FK-CONSISTENCY",
                col_target,
                "Column shortcut conflicts with table-level single-column FK; "
                "express distinct relationships at table level.",
            )
        if any(
            fk.get("columns") == [cname]
            and format_table_ref(fk.get("ref_schema"), fk["ref_table"]) == ref_tkey
            and fk.get("ref_columns") == [ref_col]
            for fk in table_fks
        ):
            continue

        _validate_fk_reference(
            fk_target=col_target,
            src_cols=[cname],
            ref_tkey=ref_tkey,
            ref_cols=[ref_col],
            columns_by_name=columns_by_name,
            tables_by_key=tables_by_key,
            table_columns_map=table_columns_map,
            candidate_keys_map=candidate_keys_map,
            report=report,
        )


def _validate_fk_reference(
    fk_target: str,
    src_cols: list[str],
    ref_tkey: str,
    ref_cols: list[str],
    columns_by_name: dict[str, dict[str, Any]],
    tables_by_key: dict[str, dict[str, Any]],
    table_columns_map: dict[str, dict[str, dict[str, Any]]],
    candidate_keys_map: dict[str, set[frozenset[str]]],
    report: QAReport,
) -> None:
    """Validate FK target table, target columns, target candidate key, and type compatibility."""
    if ref_tkey not in tables_by_key:
        report.add_error(
            "QA-FK-TARGET",
            fk_target,
            f"References missing table '{ref_tkey}'.",
        )
        return

    ref_table_cols = table_columns_map[ref_tkey]
    missing_ref_cols = [rc for rc in ref_cols if rc not in ref_table_cols]
    if missing_ref_cols:
        for rc in missing_ref_cols:
            report.add_error(
                "QA-FK-TARGET",
                fk_target,
                f"References missing column '{ref_tkey}.{rc}'.",
            )
        return

    # Referenced key validity: target columns must match a PK or UNIQUE candidate key.
    ref_key_set = frozenset(ref_cols)
    if len(ref_key_set) == len(ref_cols) and ref_key_set not in candidate_keys_map[ref_tkey]:
        report.add_error(
            "QA-FK-TARGET-KEY",
            fk_target,
            f"Referenced columns {ref_cols} on '{ref_tkey}' do not form a PK or unique key.",
        )

    # Type compatibility when determinable
    for src_col, ref_col in zip(src_cols, ref_cols, strict=True):
        src_type = sql_data_type(columns_by_name[src_col])
        tgt_type = sql_data_type(ref_table_cols[ref_col])
        status, msg = _check_type_compatibility(src_type, tgt_type)
        if status == "error":
            report.add_error("QA-FK-TYPE", fk_target, f"({src_col} -> {ref_tkey}.{ref_col}) {msg}")
        elif status == "warning":
            report.add_warning(
                "QA-FK-TYPE", fk_target, f"({src_col} -> {ref_tkey}.{ref_col}) {msg}"
            )


_CHECKLIST_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "ORDER",
        "GROUP",
        "SELECT",
        "FROM",
        "WHERE",
        "JOIN",
        "INDEX",
        "KEY",
        "TABLE",
        "DATABASE",
        "USER",
        "ROLE",
        "GRANT",
        "EXPLAIN",
        "DESCRIBE",
    }
)
_CHECKLIST_VAGUE_WORDS: frozenset[str] = frozenset({"data", "info", "temp"})
_CHECKLIST_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_CHECKLIST_LOW_CARD_TYPES: frozenset[str] = frozenset({"boolean", "enum", "tinyint"})
_CHECKLIST_MONEY_HINTS: tuple[str, ...] = (
    "salary",
    "income",
    "price",
    "fee",
    "tax",
    "discount",
    "balance",
    "revenue",
    "cost",
    "budget",
)


def _check_checklist_identifier(
    kind: str,
    name: str,
    target: str,
    issues: list[QAIssue],
    *,
    check_keywords_and_vague: bool = True,
) -> None:
    if not _CHECKLIST_IDENT_RE.match(name):
        issues.append(
            QAIssue(
                code="RCHK-NAME-FORMAT",
                severity="error",
                target=target,
                message=f"{kind} '{name}' must be lowercase English snake_case starting with a-z.",
            )
        )
    if len(name) > 30:
        issues.append(
            QAIssue(
                code="RCHK-NAME-LENGTH",
                severity="error",
                target=target,
                message=f"{kind} '{name}' exceeds 30 characters ({len(name)}).",
            )
        )
    if check_keywords_and_vague:
        if name.upper() in _CHECKLIST_SQL_KEYWORDS:
            issues.append(
                QAIssue(
                    code="RCHK-NAME-KEYWORD",
                    severity="error",
                    target=target,
                    message=f"{kind} '{name}' collides with reserved SQL keyword.",
                )
            )
        vague_hits = [tok for tok in name.split("_") if tok in _CHECKLIST_VAGUE_WORDS]
        if vague_hits:
            issues.append(
                QAIssue(
                    code="RCHK-NAME-VAGUE",
                    severity="error",
                    target=target,
                    message=f"{kind} '{name}' contains vague token(s) {vague_hits}.",
                )
            )


def evaluate_checklist(ir: dict[str, Any]) -> list[QAIssue]:
    """Check deterministic rules from references/checklist-standards.md (RCHK-*)."""
    issues: list[QAIssue] = []
    logical_fk_only = bool((ir.get("design_context") or {}).get("logical_fk_only", True))

    for table in ir.get("tables", []):
        tname = str(table.get("name") or "")
        tkey = table_key(table)
        _check_checklist_identifier("Table", tname, tkey, issues)

        if not str(table.get("description") or "").strip():
            issues.append(
                QAIssue(
                    code="RCHK-DESCRIPTION",
                    severity="error",
                    target=tkey,
                    message=f"Table '{tkey}' is missing a business description.",
                )
            )

        columns = list(table.get("columns") or [])
        cols_by_name = {c["name"]: c for c in columns if isinstance(c.get("name"), str)}
        constraints = table.get("constraints") or {}
        pk_cols = _effective_pk_columns(table)
        pk_raw = constraints.get("primary_key")
        pk_obj = pk_raw if isinstance(pk_raw, dict) else None

        if pk_cols != ["id"]:
            issues.append(
                QAIssue(
                    code="RCHK-PK-CONVENTION",
                    severity="error",
                    target=tkey,
                    message=(
                        f"Primary key on '{tkey}' must be single column 'id' "
                        f"(found {pk_cols})."
                    ),
                )
            )
        elif "id" in cols_by_name:
            id_sql = sql_data_type(cols_by_name["id"])
            id_base, _ = _normalize_sql_type(id_sql)
            if id_base != "uuid":
                issues.append(
                    QAIssue(
                        code="RCHK-PK-CONVENTION",
                        severity="error",
                        target=f"{tkey}.id",
                        message=f"Primary key 'id' must have type UUID (found {id_sql}).",
                    )
                )
        if pk_obj and pk_obj.get("name"):
            pk_name = str(pk_obj["name"])
            _check_checklist_identifier(
                "PK constraint", pk_name, tkey, issues, check_keywords_and_vague=False
            )
            expected_pk_name = f"pk_{tname}_{pk_cols[0]}" if len(pk_cols) == 1 else f"pk_{tname}"
            if pk_name != expected_pk_name:
                issues.append(
                    QAIssue(
                        code="RCHK-PK-CONVENTION",
                        severity="error",
                        target=tkey,
                        message=f"PK constraint '{pk_name}' should follow '{expected_pk_name}'.",
                    )
                )

        # Mandatory status & soft delete
        if "status" not in cols_by_name:
            issues.append(
                QAIssue(
                    code="RCHK-TABLE-STATUS",
                    severity="error",
                    target=tkey,
                    message=f"Table '{tkey}' is missing mandatory 'status' column.",
                )
            )
        for legacy_soft_col in ("is_deleted", "deleted"):
            if legacy_soft_col in cols_by_name:
                issues.append(
                    QAIssue(
                        code="RCHK-TABLE-STATUS",
                        severity="error",
                        target=f"{tkey}.{legacy_soft_col}",
                        message=(
                            "Soft delete must use 'status = DELETED' instead of "
                            f"'{legacy_soft_col}'."
                        ),
                    )
                )

        # Mandatory 4 audit columns
        for audit_col, expected_type in (
            ("created_date", "DATETIME"),
            ("last_modified_date", "DATETIME"),
            ("created_by", "VARCHAR(50)"),
            ("last_modified_by", "VARCHAR(50)"),
        ):
            col_obj = cols_by_name.get(audit_col)
            if col_obj is None:
                issues.append(
                    QAIssue(
                        code="RCHK-TABLE-AUDIT",
                        severity="error",
                        target=f"{tkey}.{audit_col}",
                        message=f"Table '{tkey}' is missing mandatory audit column '{audit_col}'.",
                    )
                )
                continue
            actual_type = sql_data_type(col_obj).strip().upper()
            if actual_type != expected_type:
                issues.append(
                    QAIssue(
                        code="RCHK-TABLE-AUDIT",
                        severity="error",
                        target=f"{tkey}.{audit_col}",
                        message=(
                            f"Audit column '{audit_col}' must be {expected_type} "
                            f"(found {actual_type})."
                        ),
                    )
                )

        # Foreign keys & reference columns
        fk_cols: set[str] = set()
        for fk_idx, fk in enumerate(constraints.get("foreign_keys") or []):
            fk_name = fk.get("name")
            if fk_name:
                _check_checklist_identifier(
                    "FK constraint",
                    str(fk_name),
                    f"{tkey}.{fk_name}",
                    issues,
                    check_keywords_and_vague=False,
                )
            if logical_fk_only and fk.get("logical_only") is not True:
                issues.append(
                    QAIssue(
                        code="RCHK-FK-NO-PHYSICAL",
                        severity="error",
                        target=f"{tkey}.{fk_name or f'foreign_keys[{fk_idx}]'}",
                        message=(
                            "Physical FK constraints are disallowed by Checklist #20; "
                            "mark 'logical_only: true' and index the FK column instead."
                        ),
                    )
                )
            for cname in fk.get("columns") or []:
                fk_cols.add(cname)

        for col in columns:
            cname = str(col.get("name") or "")
            ctarget = f"{tkey}.{cname}"
            _check_checklist_identifier("Column", cname, ctarget, issues)

            if not str(col.get("description") or "").strip():
                issues.append(
                    QAIssue(
                        code="RCHK-DESCRIPTION",
                        severity="error",
                        target=ctarget,
                        message=f"Column '{ctarget}' is missing a business description.",
                    )
                )

            if col.get("is_fk") or col.get("fk_ref"):
                fk_cols.add(cname)
                fk_ref = col.get("fk_ref") or {}
                if logical_fk_only and fk_ref and fk_ref.get("logical_only") is not True:
                    # Also allow if covered by a table-level logical_only FK
                    covered_logical = any(
                        fk.get("columns") == [cname] and fk.get("logical_only") is True
                        for fk in (constraints.get("foreign_keys") or [])
                    )
                    if not covered_logical:
                        issues.append(
                            QAIssue(
                                code="RCHK-FK-NO-PHYSICAL",
                                severity="error",
                                target=ctarget,
                                message=(
                                    "Column fk_ref must carry 'logical_only: true' "
                                    "(Checklist #20: no physical FK constraints)."
                                ),
                            )
                        )

            raw_sql = sql_data_type(col)
            base_norm, params = _normalize_sql_type(raw_sql)

            if base_norm == "boolean" and cname.startswith(("is_", "can_", "has_")):
                issues.append(
                    QAIssue(
                        code="RCHK-COL-BOOLEAN-PREFIX",
                        severity="error",
                        target=ctarget,
                        message=f"Boolean column '{cname}' must omit 'is_'/'can_'/'has_' prefix.",
                    )
                )

            if base_norm == "timestamp" and cname not in {"created_date", "last_modified_date"}:
                if cname.endswith("_date") or not cname.endswith("_at"):
                    issues.append(
                        QAIssue(
                            code="RCHK-COL-DATETIME-NAME",
                            severity="error",
                            target=ctarget,
                            message=(
                                f"DATETIME column '{cname}' should end with '_at' "
                                "(not '_date')."
                            ),
                        )
                    )
            elif base_norm == "date" and not cname.endswith("_date"):
                issues.append(
                    QAIssue(
                        code="RCHK-COL-DATETIME-NAME",
                        severity="error",
                        target=ctarget,
                        message=f"DATE column '{cname}' should end with '_date'.",
                    )
                )

            if cname not in fk_cols and cname.startswith(f"{tname}_"):
                issues.append(
                    QAIssue(
                        code="RCHK-COL-TABLE-PREFIX",
                        severity="error",
                        target=ctarget,
                        message=(
                            f"Column '{cname}' should not repeat its own table "
                            f"prefix '{tname}_'."
                        ),
                    )
                )

            if base_norm in {"char", "varchar", "nchar", "nvarchar"} and not params:
                issues.append(
                    QAIssue(
                        code="RCHK-TYPE-BOUND",
                        severity="error",
                        target=ctarget,
                        message=f"Column '{cname}' ({raw_sql}) must specify an explicit length.",
                    )
                )
            elif base_norm == "decimal":
                if len(params) < 2:
                    issues.append(
                        QAIssue(
                            code="RCHK-TYPE-BOUND",
                            severity="error",
                            target=ctarget,
                            message=f"DECIMAL column '{cname}' must specify precision and scale.",
                        )
                    )
                elif any(tok in cname for tok in _CHECKLIST_MONEY_HINTS) and params != ("19", "4"):
                    issues.append(
                        QAIssue(
                            code="RCHK-TYPE-BOUND",
                            severity="error",
                            target=ctarget,
                            message=(
                                f"Monetary column '{cname}' should use DECIMAL(19,4) "
                                f"(found {raw_sql})."
                            ),
                        )
                    )

            if cname.endswith("_year") and base_norm in {"integer", "bigint", "mediumint"}:
                issues.append(
                    QAIssue(
                        code="RCHK-TYPE-BOUND",
                        severity="error",
                        target=ctarget,
                        message=f"Year column '{cname}' should use SMALLINT (found {raw_sql}).",
                    )
                )

        # Indexes
        seen_single_idx_cols: set[str] = set()
        for idx in table.get("indexes") or []:
            idx_name = str(idx.get("name") or "")
            idx_cols = list(idx.get("columns") or [])
            _check_checklist_identifier(
                "Index", idx_name, f"{tkey}.{idx_name}", issues, check_keywords_and_vague=False
            )
            if len(idx_cols) > 1:
                issues.append(
                    QAIssue(
                        code="RCHK-INDEX-COMPOSITE",
                        severity="error",
                        target=f"{tkey}.{idx_name}",
                        message=(
                            f"Composite index '{idx_name}' {idx_cols} violates Checklist #12 "
                            "(single-column indexes only)."
                        ),
                    )
                )
            elif len(idx_cols) == 1:
                icol = idx_cols[0]
                if idx_name != f"idx_{icol}":
                    issues.append(
                        QAIssue(
                            code="RCHK-INDEX-NAMING",
                            severity="error",
                            target=f"{tkey}.{idx_name}",
                            message=f"Index '{idx_name}' must follow 'idx_{icol}'.",
                        )
                    )
                if icol in seen_single_idx_cols:
                    issues.append(
                        QAIssue(
                            code="RCHK-INDEX-DUPLICATE",
                            severity="error",
                            target=f"{tkey}.{idx_name}",
                            message=f"Duplicate single-column index on '{tkey}.{icol}'.",
                        )
                    )
                seen_single_idx_cols.add(icol)
                if icol in cols_by_name:
                    ibase, _ = _normalize_sql_type(sql_data_type(cols_by_name[icol]))
                    if (
                        ibase in _CHECKLIST_LOW_CARD_TYPES
                        or icol == "status"
                        or icol.endswith("_status")
                    ):
                        issues.append(
                            QAIssue(
                                code="RCHK-INDEX-LOW-CARDINALITY",
                                severity="error",
                                target=f"{tkey}.{idx_name}",
                                message=(
                                    f"Index '{idx_name}' targets low-cardinality "
                                    f"column '{icol}'."
                                ),
                            )
                        )

        # Every FK column must have a single-column index idx_<col>
        for fk_col in sorted(fk_cols):
            if fk_col not in seen_single_idx_cols:
                issues.append(
                    QAIssue(
                        code="RCHK-FK-INDEX",
                        severity="error",
                        target=f"{tkey}.{fk_col}",
                        message=(
                            f"FK column '{fk_col}' must have single-column index "
                            f"'idx_{fk_col}'."
                        ),
                    )
                )

        # Time-growing log/history tables must be partitioned by year/month
        if tname.endswith(("_history", "_log")) or table.get("is_high_volume"):
            part = table.get("partition")
            granularity = (part or {}).get("granularity") if isinstance(part, dict) else None
            valid_grans = {"yearly", "monthly", "year", "month"}
            if not isinstance(part, dict) or granularity not in valid_grans:
                issues.append(
                    QAIssue(
                        code="RCHK-PARTITION-HISTORY",
                        severity="error",
                        target=tkey,
                        message=(
                            f"History/log table '{tkey}' requires yearly or monthly "
                            "partitioning."
                        ),
                    )
                )

    return issues


def evaluate_qa(
    ir: dict[str, Any],
    stage: Stage = "design",
    *,
    check_checklist: bool = False,
) -> QAReport:
    """Run deterministic structural QA checks on an IR dictionary.

    Args:
        ir: Loaded IR dictionary.
        stage: 'design' for intermediate design validation (ERDs optional) or
            'delivery' for pre-delivery structural validation (ERD metadata required).
    """
    report = QAReport(stage=stage)
    report.checked_artifacts.append("ir_schema")
    report.not_checked.extend(
        [
            "docx_artifact (not inspected by scripts/qa_check.py)",
            "erd_rendered_images (not inspected by scripts/qa_check.py)",
            "semantic_3nf_and_performance (AI Agent analysis required)",
        ]
    )

    schema = load_json(DEFAULT_SCHEMA_PATH)
    validator = jsonschema.Draft202012Validator(schema)
    schema_errors = list(validator.iter_errors(ir))
    if schema_errors:
        for exc in schema_errors:
            report.add_error("QA-SCHEMA", exc.json_path, exc.message)
        return report

    report.checked_artifacts.append("ir_structure")

    profile = (ir.get("design_context") or {}).get("standards_profile")
    checklist_active = bool(check_checklist or profile == "checklist")

    for table in ir.get("tables", []):
        for column in table.get("columns", []):
            target = f"{table_key(table)}.{column['name']}"
            approval = column.get("input_adjustment_approval") or {}
            has_approval = bool(approval.get("approved_by") or approval.get("approval_reference"))

            nullable_changed = isinstance(column.get("input_nullable"), bool) and column[
                "input_nullable"
            ] != column.get("nullable")

            input_type = column.get("input_data_type")
            designed_type = sql_data_type(column)
            type_changed = False
            if isinstance(input_type, str):
                in_parsed = _parse_raw_sql_type(input_type)
                out_parsed = _parse_raw_sql_type(designed_type)
                if in_parsed[0] is not None and out_parsed[0] is not None:
                    type_changed = in_parsed != out_parsed
                else:
                    type_changed = input_type.strip().lower() != designed_type.strip().lower()

            if nullable_changed and not has_approval:
                if checklist_active:
                    report.add_warning(
                        "QA-CHECKLIST-INPUT-ADJUSTED",
                        target,
                        "Input nullable aligned to Checklist standard "
                        "(auto-applied without re-asking; summarize for Dev/SA review).",
                    )
                else:
                    report.add_error(
                        "QA-INPUT-ADJUSTMENT",
                        target,
                        "Changing input nullable requires user confirmation.",
                    )
            if type_changed and not has_approval:
                if checklist_active:
                    report.add_warning(
                        "QA-CHECKLIST-INPUT-ADJUSTED",
                        target,
                        f"Input type '{input_type}' aligned to '{designed_type}' per Checklist "
                        "standard (auto-applied without re-asking; summarize for Dev/SA review).",
                    )
                elif _is_adding_missing_bounds(input_type, designed_type):
                    report.add_error(
                        "QA-INPUT-BOUND-FABRICATED",
                        target,
                        f"Do not infer or fabricate missing bounds '{designed_type}' for "
                        f"unbounded input type '{input_type}'; preserve the exact Sheet type "
                        "or obtain explicit user confirmation (input_adjustment_approval).",
                    )
                else:
                    report.add_error(
                        "QA-INPUT-ADJUSTMENT",
                        target,
                        "Changing input type/bounds requires explicit user confirmation.",
                    )

        for trig in table.get("triggers") or []:
            if trig.get("status") in {"inferred", "proposed"} or trig.get("needs_confirmation"):
                report.add_warning(
                    "QA-TRIGGER-INFERRED",
                    table_key(table),
                    f"Trigger '{trig.get('name') or '<unnamed>'}' should not be inferred or "
                    "proposed; DOCX trigger output is fixed to N/A.",
                )

    # Surface unknown DBMS explicitly as a warning rather than assuming a default.
    target_dbms = ir.get("target_dbms")
    if not target_dbms or target_dbms == "unknown":
        report.add_warning(
            "QA-DBMS-UNKNOWN",
            "ir.target_dbms",
            "Target DBMS is unknown; DBMS-dependent physical design decisions remain pending.",
        )

    # Detect duplicate table identifiers before building lookup maps.
    tables_by_key: dict[str, dict[str, Any]] = {}
    for table in ir.get("tables", []):
        tkey = table_key(table)
        if tkey in tables_by_key:
            report.add_error(
                "QA-DUP-TABLE",
                tkey,
                f"Duplicate table identifier '{tkey}'.",
            )
            continue
        tables_by_key[tkey] = table

    # Pass 1: per-table structure, keys, constraints, indexes, partitions
    table_columns_map: dict[str, dict[str, dict[str, Any]]] = {}
    candidate_keys_map: dict[str, set[frozenset[str]]] = {}
    for tkey, table in tables_by_key.items():
        cols_by_name = _validate_table_structure(tkey, table, report)
        table_columns_map[tkey] = cols_by_name
        candidate_keys_map[tkey] = _candidate_key_sets(table)

    # Pass 2: cross-table foreign keys, target key validity, type compatibility
    for tkey, table in tables_by_key.items():
        _validate_foreign_keys(
            tkey=tkey,
            table=table,
            columns_by_name=table_columns_map[tkey],
            tables_by_key=tables_by_key,
            table_columns_map=table_columns_map,
            candidate_keys_map=candidate_keys_map,
            report=report,
        )

    # Pass 3: ERD structural metadata checks (stage-aware)
    erd_diagrams = ir.get("erd_diagrams") or []
    # Legacy multi-diagram baselines remain inspectable at design stage. New
    # deliveries must contain a single overall diagram with full field detail.
    detailed_erds = [
        d for d in erd_diagrams if d.get("diagram_type") == "db-schema" or d.get("level") == 2
    ]
    if stage == "delivery" and erd_diagrams:
        if len(erd_diagrams) != 1:
            report.add_error(
                "QA-ERD-COUNT",
                "ir.erd_diagrams",
                "Delivery requires exactly one complete overall ERD.",
            )
        for erd in erd_diagrams:
            if erd.get("level") != 1 or erd.get("diagram_type") != "db-schema":
                report.add_error(
                    "QA-ERD-OVERVIEW",
                    f"erd.{erd.get('id')}",
                    "The overall ERD must use level 1 and diagram_type 'db-schema'.",
                )
            if erd.get("stub_tables"):
                report.add_error(
                    "QA-ERD-STUB-NOT-ALLOWED",
                    f"erd.{erd.get('id')}",
                    "All tables must be full definitions in the overall ERD; no stubs.",
                )
            renderer = str(erd.get("renderer") or "").strip().lower()
            if renderer and not renderer.startswith("diagram-design"):
                report.add_error(
                    "QA-ERD-RENDERER",
                    f"erd.{erd.get('id')}",
                    f"ERD renderer must be 'diagram-design' (found {erd.get('renderer')!r}); "
                    "custom or fallback ERD renderers are disallowed.",
                )
    if erd_diagrams:
        report.checked_artifacts.append("erd_metadata")
        for erd in erd_diagrams:
            erd_id = erd.get("id", "<unknown>")
            erd_tables = list(erd.get("tables") or [])
            erd_stubs = list(erd.get("stub_tables") or [])
            for tbl_ref in erd_tables:
                if tbl_ref not in tables_by_key:
                    report.add_error(
                        "QA-ERD-TABLE",
                        f"erd.{erd_id}",
                        f"ERD '{erd_id}' references unknown table '{tbl_ref}'.",
                    )
            for stub_ref in erd_stubs:
                if stub_ref not in tables_by_key:
                    report.add_error(
                        "QA-ERD-STUB",
                        f"erd.{erd_id}",
                        f"ERD '{erd_id}' references unknown stub table '{stub_ref}'.",
                    )
            if erd in detailed_erds:
                overlap = sorted(set(erd_tables) & set(erd_stubs))
                for dup_tbl in overlap:
                    report.add_error(
                        "QA-ERD-STUB-OVERLAP",
                        f"erd.{erd_id}",
                        f"Table '{dup_tbl}' appears as both full table and external stub "
                        f"in '{erd_id}'.",
                    )

        if detailed_erds:
            covered_tables = {tbl for erd in detailed_erds for tbl in erd.get("tables", [])}
            for tkey in tables_by_key:
                if tkey not in covered_tables:
                    report.add_error(
                        "QA-ERD-COVERAGE",
                        tkey,
                        f"Table '{tkey}' is not fully represented in the detailed ERD scope.",
                    )

            # Verify every declared FK relationship (including cross-module & composite FKs)
            # is covered in a detailed ERD where source is a full table and target
            # appears as either a full table or an external stub.
            for tkey, table in tables_by_key.items():
                for fk in extract_table_foreign_keys(table):
                    ref_tkey = fk["ref_table"]
                    if ref_tkey not in tables_by_key:
                        continue  # Already reported as QA-FK-TARGET
                    covered = any(
                        tkey in (erd.get("tables") or [])
                        and (
                            ref_tkey in (erd.get("tables") or [])
                            or ref_tkey in (erd.get("stub_tables") or [])
                        )
                        for erd in detailed_erds
                    )
                    if not covered:
                        cols_str = ", ".join(fk["columns"])
                        report.add_error(
                            "QA-ERD-FK-COVERAGE",
                            f"{tkey}({cols_str})->{ref_tkey}",
                            f"Declared FK from '{tkey}({cols_str})' to '{ref_tkey}' is not "
                            "covered by the detailed ERD scope.",
                        )
        elif stage == "delivery" and tables_by_key:
            report.add_error(
                "QA-ERD-MISSING",
                "ir.erd_diagrams",
                "Delivery validation requires one overall db-schema ERD covering all tables.",
            )

    else:
        report.not_checked.append("erd_metadata (not present in IR)")
        if stage == "delivery" and tables_by_key:
            report.add_error(
                "QA-ERD-MISSING",
                "ir.erd_diagrams",
                "Delivery validation requires one overall db-schema ERD covering all tables.",
            )

    profile = (ir.get("design_context") or {}).get("standards_profile")
    if check_checklist or profile == "checklist":
        report.checked_artifacts.append("checklist_standards")
        for issue in evaluate_checklist(ir):
            report.errors.append(issue)

    return report


def evaluate_erd_artifacts(
    ir: dict[str, Any],
    *,
    workspace_root: Path | None = None,
    expected_fingerprints: dict[str, str] | None = None,
    min_width: int = 200,
    min_height: int = 100,
) -> QAReport:
    """Run deterministic Artifact QA on exported ERD HTML/SVG and PNG files.

    Does NOT claim semantic or visual ERD correctness; semantic & visual review
    must be performed separately by the AI Agent.
    """
    report = QAReport(stage="delivery")
    report.checked_artifacts = [
        "erd_artifact_paths",
        "erd_png_integrity",
        "erd_png_dimensions",
    ]
    report.not_checked = [
        "erd_semantic_and_visual_fidelity (AI review required; valid PNG does not prove accuracy)",
    ]

    erds = ir.get("erd_diagrams") or []
    workspace_root = workspace_root or Path.cwd()
    if expected_fingerprints is None:
        expected_fingerprints = {str(d.get("id")): compute_erd_fingerprint(ir, d) for d in erds}
    report.checked_artifacts.append("erd_content_fingerprints")
    if not erds:
        report.add_error(
            "QA-ERD-MISSING",
            "ir.erd_diagrams",
            "No ERD entries found in Design IR for artifact verification.",
        )
        return report

    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:  # pragma: no cover - dependency guard
        report.add_error(
            "QA-ERD-PILLOW",
            "environment",
            f"Pillow is required for PNG artifact verification: {exc}",
        )
        return report

    for erd in erds:
        erd_id = str(erd.get("id") or "<unknown>")
        target = f"erd.{erd_id}"

        renderer = str(erd.get("renderer") or "").strip().lower()
        if renderer and not renderer.startswith("diagram-design"):
            report.add_error(
                "QA-ERD-RENDERER",
                target,
                f"ERD renderer must be 'diagram-design' (found {erd.get('renderer')!r}); "
                "custom or fallback ERD renderers are disallowed.",
            )

        # Fingerprint staleness check when caller supplies freshly computed fingerprints
        if expected_fingerprints and erd_id in expected_fingerprints:
            recorded = erd.get("content_hash")
            expected = expected_fingerprints[erd_id]
            if recorded != expected:
                report.add_error(
                    "QA-ERD-STALE",
                    target,
                    f"ERD '{erd_id}' content_hash is stale or missing "
                    f"(recorded={recorded!r}, expected={expected!r}).",
                )

        # Spec HTML/SVG source verification when recorded
        spec_raw = erd.get("spec_path")
        if spec_raw:
            spec_path = resolve_workspace_path(spec_raw, workspace_root)
            if not is_safe_workspace_path(spec_path, workspace_root):
                report.add_error(
                    "QA-ERD-PATH-UNSAFE",
                    target,
                    f"ERD spec_path '{spec_raw}' resolves outside workspace boundary.",
                )
            elif not spec_path.is_file():
                report.add_error(
                    "QA-ERD-SPEC-MISSING",
                    target,
                    f"ERD source spec '{spec_path}' does not exist.",
                )
            elif spec_path.stat().st_size == 0:
                report.add_error(
                    "QA-ERD-SPEC-EMPTY",
                    target,
                    f"ERD source spec '{spec_path}' is empty.",
                )

        # Companion editable .drawio file verification when recorded
        drawio_raw = erd.get("drawio_path")
        if drawio_raw:
            report.checked_artifacts.append("erd_drawio_artifact")
            drawio_path = resolve_workspace_path(drawio_raw, workspace_root)
            if not is_safe_workspace_path(drawio_path, workspace_root):
                report.add_error(
                    "QA-ERD-PATH-UNSAFE",
                    target,
                    f"ERD drawio_path '{drawio_raw}' resolves outside workspace boundary.",
                )
            elif not drawio_path.is_file():
                report.add_error(
                    "QA-ERD-DRAWIO-MISSING",
                    target,
                    f"Companion editable ERD file '{drawio_path}' does not exist.",
                )
            elif drawio_path.stat().st_size == 0:
                report.add_error(
                    "QA-ERD-DRAWIO-EMPTY",
                    target,
                    f"Companion editable ERD file '{drawio_path}' is empty.",
                )
            else:
                try:
                    root = ET.parse(drawio_path).getroot()
                    if root.tag != "mxfile":
                        report.add_error(
                            "QA-ERD-DRAWIO-INVALID",
                            target,
                            f"Companion ERD '{drawio_path.name}' root tag must be 'mxfile', "
                            f"found '{root.tag}'.",
                        )
                except (OSError, ET.ParseError) as exc:
                    report.add_error(
                        "QA-ERD-DRAWIO-INVALID",
                        target,
                        f"Companion ERD '{drawio_path.name}' is not valid XML: {exc}",
                    )

        # PNG image verification (mandatory for DOCX embedding)
        img_raw = erd.get("image_path")
        if not img_raw:
            report.add_error(
                "QA-ERD-PNG-MISSING",
                target,
                f"ERD '{erd_id}' is missing image_path for PNG export.",
            )
            continue

        img_path = resolve_workspace_path(img_raw, workspace_root)
        if not is_safe_workspace_path(img_path, workspace_root):
            report.add_error(
                "QA-ERD-PATH-UNSAFE",
                target,
                f"ERD image_path '{img_raw}' resolves outside workspace boundary.",
            )
            continue

        if not img_path.is_file():
            report.add_error(
                "QA-ERD-PNG-MISSING",
                target,
                f"ERD PNG artifact '{img_path}' does not exist.",
            )
            continue

        try:
            with Image.open(img_path) as img:
                if img.width * img.height > 64_000_000:
                    raise ValueError("ERD PNG exceeds the 64 million pixel export budget")
                img.verify()
            with Image.open(img_path) as img:
                fmt = img.format
                width, height = img.size
        except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError) as exc:
            report.add_error(
                "QA-ERD-PNG-CORRUPT",
                target,
                f"ERD PNG artifact '{img_path}' is unreadable or corrupted: {exc}",
            )
            continue

        if fmt != "PNG":
            report.add_error(
                "QA-ERD-PNG-FORMAT",
                target,
                f"Expected PNG image for '{erd_id}', found format '{fmt}'.",
            )
        if width <= 0 or height <= 0:
            report.add_error(
                "QA-ERD-PNG-DIMENSIONS",
                target,
                f"ERD PNG '{img_path.name}' has non-positive dimensions ({width}x{height}).",
            )
        elif width < min_width or height < min_height:
            report.add_warning(
                "QA-ERD-PNG-SMALL",
                target,
                f"ERD PNG '{img_path.name}' dimensions ({width}x{height}) are below "
                f"recommended minimum ({min_width}x{min_height}).",
            )

    return report


def run_qa_checks(
    ir: dict[str, Any],
    stage: Stage = "design",
    *,
    check_checklist: bool = False,
) -> list[str]:
    """Run deterministic structural QA assertions and return blocking error strings."""
    report = evaluate_qa(ir, stage=stage, check_checklist=check_checklist)
    return [err.format_line() for err in report.errors]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run deterministic structural QA checks on TKCSDL IR JSON."
    )
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument(
        "--stage",
        default="design",
        choices=["design", "delivery"],
        help="Validation stage: 'design' (ERDs optional) or 'delivery' (ERD metadata required)",
    )
    parser.add_argument(
        "--check-erd-artifacts",
        action="store_true",
        help="Also verify exported ERD spec/PNG artifact existence, format, and dimensions",
    )
    parser.add_argument(
        "--checklist",
        action="store_true",
        help=(
            "Enforce RCHK-* Checklist thiết kế CSDL rules (naming, UUID PK, status, "
            "audit, single-col indexes, no physical FKs, partitions)"
        ),
    )
    parser.add_argument(
        "--workspace-root",
        type=Path,
        default=None,
        help="Optional workspace boundary directory for verifying safe ERD artifact paths",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit full QA report as JSON",
    )
    args = parser.parse_args()

    try:
        ir = load_json(args.ir)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": "QA-INPUT", "message": str(exc)}, ensure_ascii=False))
        sys.exit(1)
    report = evaluate_qa(ir, stage=args.stage, check_checklist=args.checklist)
    if args.check_erd_artifacts and report.passed:
        art_report = evaluate_erd_artifacts(
            ir, workspace_root=args.workspace_root or args.ir.resolve().parent
        )
        report.checked_artifacts.extend(art_report.checked_artifacts)
        for item in art_report.not_checked:
            if item not in report.not_checked:
                report.not_checked.append(item)
        report.errors.extend(art_report.errors)
        report.warnings.extend(art_report.warnings)

    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"QA stage: {report.stage}")
        print(f"Checked: {', '.join(report.checked_artifacts)}")
        print(f"Not checked: {', '.join(report.not_checked)}")
        for warn in report.warnings:
            print(warn.format_line(), file=sys.stderr)
        for err in report.errors:
            print(err.format_line(), file=sys.stderr)
        if report.passed:
            print(f"Structural QA passed ({len(report.warnings)} warning(s)).")
        else:
            print(
                f"Structural QA failed ({len(report.errors)} error(s), "
                f"{len(report.warnings)} warning(s)).",
                file=sys.stderr,
            )

    if not report.passed:
        sys.exit(1)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
