"""Automated QA checks for IR integrity, ERD coverage, and DOCX consistency."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, table_key, validate_ir_schema


def run_qa_checks(ir: dict[str, Any]) -> list[str]:
    """Run structural QA assertions on IR JSON and return a list of error messages."""
    errors: list[str] = []

    try:
        validate_ir_schema(ir)
    except Exception as exc:  # pragma: no cover - detailed message reported to caller
        errors.append(f"IR schema validation failed: {exc}")
        return errors

    tables_by_key: dict[str, dict[str, Any]] = {table_key(t): t for t in ir.get("tables", [])}

    # 1. Every table must have at least one PK column.
    for key, table in tables_by_key.items():
        pk_cols = [c for c in table.get("columns", []) if c.get("is_pk")]
        if not pk_cols:
            errors.append(f"[QA-PK] Table '{key}' has no primary key column.")

    # 2. Every FK must point to an existing table and column.
    for key, table in tables_by_key.items():
        for col in table.get("columns", []):
            if not col.get("is_fk"):
                continue
            fk_ref = col.get("fk_ref")
            if not fk_ref:
                errors.append(f"[QA-FK] Column '{key}.{col['name']}' has is_fk=true but missing fk_ref.")
                continue
            ref_tbl_key = f"{fk_ref['schema']}.{fk_ref['table']}"
            ref_tbl = tables_by_key.get(ref_tbl_key)
            if not ref_tbl:
                errors.append(f"[QA-FK] '{key}.{col['name']}' references missing table '{ref_tbl_key}'.")
                continue
            ref_cols = {c["name"] for c in ref_tbl.get("columns", [])}
            if fk_ref["column"] not in ref_cols:
                errors.append(
                    f"[QA-FK] '{key}.{col['name']}' references missing column '{ref_tbl_key}.{fk_ref['column']}'."
                )

    # 3. Every table must appear in at least one Level 2 ERD when ERDs are populated.
    level2_erds = [d for d in ir.get("erd_diagrams", []) if d.get("level") == 2]
    if level2_erds:
        covered_tables = {tbl for erd in level2_erds for tbl in erd.get("tables", [])}
        for key in tables_by_key:
            if key not in covered_tables:
                errors.append(f"[QA-ERD] Table '{key}' is not included in any Level 2 ERD.")

    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Run automated QA checks on TKCSDL IR JSON.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    errors = run_qa_checks(ir)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        sys.exit(1)
    print("QA checks passed.")


if __name__ == "__main__":
    main()
