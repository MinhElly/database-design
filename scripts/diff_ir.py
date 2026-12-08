"""Deterministic structural IR comparison and selective ERD update planning.

Compares a validated baseline Design IR against an updated Design IR without
performing semantic rename inference, authorizing destructive changes, or
connecting to any database.

Responsibilities:
- Validate both IRs via design-stage structural QA before comparison.
- Detect structural and metadata changes deterministically (order-insensitive
  across collections, order-sensitive for composite keys, FKs, indexes, and
  partition keys).
- Enforce `input_scope` (`full`, `partial`, `unknown`) safeguards so absence
  from partial or unknown inputs never implies deletion.
- Accept only explicit confirmed rename correspondences supplied by the AI/user.
- Flag destructive or potentially incompatible changes with structural FK
  dependency discovery.
- Plan selective ERD reuse vs regeneration via deterministic ERD fingerprinting helpers.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Literal

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import (  # noqa: E402
    can_reuse_erd_artifact,
    compute_erd_fingerprint,
    extract_table_foreign_keys,
    extract_table_pk_columns,
    load_json,
    save_json,
    sql_data_type,
    table_key,
    validate_ir_schema,
)
from scripts.qa_check import _normalize_sql_type, evaluate_qa  # noqa: E402

DIFF_VERSION = "1.0.0"
InputScope = Literal["full", "partial", "unknown"]

_NUMERIC_WIDTH_ORDER = {
    "tinyint": 1,
    "smallint": 2,
    "integer": 3,
    "bigint": 4,
    "float": 5,
    "double": 6,
}


class IRDiffError(Exception):
    """Raised when IR inputs or rename specifications are invalid for comparison."""


# `_effective_pk_list` delegates to `extract_table_pk_columns` in `scripts.ir_utils`.
_effective_pk_list = extract_table_pk_columns


def _canonical_fk_tuple(fk: dict[str, Any]) -> tuple[Any, ...]:
    return (
        tuple(fk.get("columns") or []),
        fk.get("ref_table"),
        tuple(fk.get("ref_columns") or []),
        (fk.get("on_delete") or "").upper(),
        (fk.get("on_update") or "").upper(),
    )


def _canonical_unique_list(table: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for uc in (table.get("constraints") or {}).get("unique_constraints") or []:
        items.append(
            {
                "name": uc.get("name"),
                "columns": list(uc.get("columns") or []),
            }
        )
    return sorted(items, key=lambda x: (tuple(x["columns"]), x.get("name") or ""))


def _canonical_check_list(table: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for chk in (table.get("constraints") or {}).get("check_constraints") or []:
        expr = " ".join(str(chk.get("expression") or "").split())
        items.append(
            {
                "name": chk.get("name"),
                "columns": sorted(chk.get("columns") or []),
                "expression": expr,
            }
        )
    return sorted(items, key=lambda x: (x["expression"], x.get("name") or ""))


def _canonical_indexes_map(table: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for idx in table.get("indexes") or []:
        out[idx["name"]] = {
            "name": idx["name"],
            "columns": list(idx.get("columns") or []),
            "index_type": (idx.get("index_type") or "btree").lower(),
            "unique": bool(idx.get("unique", False)),
            "where": idx.get("where"),
        }
    return out


def _canonical_partition(table: dict[str, Any]) -> dict[str, Any] | None:
    part = table.get("partition")
    if not isinstance(part, dict):
        return None
    return {
        "strategy": part.get("strategy"),
        "key_columns": list(part.get("key_columns") or []),
        "granularity": part.get("granularity"),
        "retention": part.get("retention"),
    }


def _canonical_fds(table: dict[str, Any]) -> set[tuple[tuple[str, ...], tuple[str, ...]]]:
    fds: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()
    for fd in table.get("functional_dependencies") or []:
        det = tuple(sorted(fd.get("determinant") or []))
        dep = tuple(sorted(fd.get("dependent") or []))
        fds.add((det, dep))
    return fds


def _parse_int_param(raw: str) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*", raw)
    return int(m.group(1)) if m else None


def _assess_type_change_risk(prev_type: str, curr_type: str) -> tuple[bool, str | None]:
    """Deterministically flag narrowing or cross-family SQL data type changes."""
    p_base, p_params = _normalize_sql_type(prev_type)
    c_base, c_params = _normalize_sql_type(curr_type)

    if p_base is None or c_base is None:
        return (
            True,
            f"Unrecognized SQL type change '{prev_type}' -> '{curr_type}'; verify manually.",
        )

    if p_base != c_base:
        # Widening integer family (e.g., smallint -> integer -> bigint) is generally non-breaking.
        if (
            p_base in _NUMERIC_WIDTH_ORDER
            and c_base in _NUMERIC_WIDTH_ORDER
            and _NUMERIC_WIDTH_ORDER[c_base] > _NUMERIC_WIDTH_ORDER[p_base]
            and p_base in {"tinyint", "smallint", "integer"}
            and c_base in {"smallint", "integer", "bigint"}
        ):
            return False, None
        # Widening varchar -> text is generally non-breaking.
        if p_base in {"char", "varchar"} and c_base == "text":
            return False, None
        return True, f"Data type changed incompatibly or narrowed: '{prev_type}' -> '{curr_type}'."

    # Same canonical base type: check length / precision / scale narrowing.
    if bool(re.search(r"\bunsigned\b", prev_type, re.I)) != bool(
        re.search(r"\bunsigned\b", curr_type, re.I)
    ):
        return True, "Signedness changed; verify existing values."
    if p_params and p_params[0].lower() == "max" and c_params and c_params[0].lower() != "max":
        return True, "MAX/unbounded length narrowed."
    if p_base == "decimal" and len(p_params) == len(c_params) == 2:
        values = [_parse_int_param(v) for v in (*p_params, *c_params)]
        if all(v is not None for v in values):
            pp, ps, cp, cs = values
            if cp - cs < pp - ps or cs < ps:
                return True, "Decimal integer capacity or fractional precision narrowed."
            return False, None
    if p_params and c_params:
        p_ints = [_parse_int_param(x) for x in p_params]
        c_ints = [_parse_int_param(x) for x in c_params]
        if all(v is not None for v in p_ints) and all(v is not None for v in c_ints):
            if len(p_ints) == len(c_ints):
                for pv, cv in zip(p_ints, c_ints, strict=True):
                    if cv is not None and pv is not None and cv < pv:
                        return (
                            True,
                            f"Type length/precision narrowed: '{prev_type}' -> '{curr_type}'.",
                        )
            else:
                return True, f"Type parameters changed: '{prev_type}' -> '{curr_type}'."
    elif not p_params and c_params:
        return (
            True,
            f"Unbounded type narrowed with explicit bounds: '{prev_type}' -> '{curr_type}'.",
        )

    return False, None


def _build_fk_dependency_map(ir: dict[str, Any]) -> dict[str, set[str]]:
    """Map each table key to the set of tables that directly reference it via declared FKs."""
    dependents: dict[str, set[str]] = {}
    for tbl in ir.get("tables", []):
        src_key = table_key(tbl)
        for fk in extract_table_foreign_keys(tbl):
            ref_key = fk["ref_table"]
            if ref_key != src_key:
                dependents.setdefault(ref_key, set()).add(src_key)
    return dependents


def _merge_dependency_maps(
    map_a: dict[str, set[str]],
    map_b: dict[str, set[str]],
) -> dict[str, list[str]]:
    merged: dict[str, set[str]] = {}
    for src_map in (map_a, map_b):
        for k, vals in src_map.items():
            merged.setdefault(k, set()).update(vals)
    return {k: sorted(v) for k, v in sorted(merged.items())}


def _normalize_renames(
    renames: dict[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]], list[dict[str, Any]]]:
    """Separate confirmed renames from unconfirmed/ambiguous rename candidates."""
    confirmed_tables: dict[str, dict[str, Any]] = {}
    confirmed_columns: dict[tuple[str, str], dict[str, Any]] = {}
    ambiguous: list[dict[str, Any]] = []

    if not renames:
        return confirmed_tables, confirmed_columns, ambiguous

    for entry in renames.get("tables") or []:
        prev_t = entry.get("previous")
        curr_t = entry.get("current")
        if not prev_t or not curr_t:
            raise IRDiffError("Table rename entry requires 'previous' and 'current' identifiers.")
        if entry.get("confirmed") is True:
            confirmed_tables[str(prev_t)] = entry
        else:
            ambiguous.append(
                {
                    "kind": "ambiguous_table_rename",
                    "previous": str(prev_t),
                    "current": str(curr_t),
                    "reason": entry.get("reason")
                    or "Suspected table rename is not confirmed; requires explicit confirmation.",
                }
            )

    for entry in renames.get("columns") or []:
        tbl = entry.get("table")
        prev_c = entry.get("previous")
        curr_c = entry.get("current")
        if not tbl or not prev_c or not curr_c:
            raise IRDiffError(
                "Column rename entry requires 'table', 'previous', and 'current' identifiers."
            )
        if entry.get("confirmed") is True:
            confirmed_columns[(str(tbl), str(prev_c))] = entry
        else:
            ambiguous.append(
                {
                    "kind": "ambiguous_column_rename",
                    "table": str(tbl),
                    "previous": str(prev_c),
                    "current": str(curr_c),
                    "reason": entry.get("reason")
                    or "Suspected column rename is not confirmed; requires explicit confirmation.",
                }
            )

    return confirmed_tables, confirmed_columns, ambiguous


def diff_ir(
    previous_ir: dict[str, Any],
    current_ir: dict[str, Any],
    *,
    input_scope: InputScope = "unknown",
    renames: dict[str, Any] | None = None,
    scoped_modules: list[str] | None = None,
    scoped_tables: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically compare validated baseline and updated Design IR dictionaries."""
    if input_scope not in {"full", "partial", "unknown"}:
        raise IRDiffError(
            f"Invalid input_scope '{input_scope}'. Must be 'full', 'partial', or 'unknown'."
        )

    prev_qa = evaluate_qa(previous_ir, stage="design")
    if not prev_qa.passed:
        errs = "; ".join(e.format_line() for e in prev_qa.errors)
        raise IRDiffError(f"Previous IR failed design-stage QA: {errs}")

    # In partial/unknown scope, a modified child table may reference an untouched parent table
    # that lives in previous_ir; validate against the combined table context while keeping
    # full-scope inputs strictly self-contained.
    import copy

    import jsonschema

    try:
        validate_ir_schema(current_ir)
    except (jsonschema.ValidationError, jsonschema.SchemaError) as exc:
        raise IRDiffError(f"Current IR schema error at {exc.json_path}: {exc.message}") from exc
    confirmed_tbl_renames, confirmed_col_renames, unresolved_changes = _normalize_renames(renames)
    curr_for_qa = current_ir
    if input_scope in {"partial", "unknown"}:
        curr_keys = {table_key(t) for t in current_ir.get("tables", [])}
        preserved_refs = [
            copy.deepcopy(t)
            for t in previous_ir.get("tables", [])
            if table_key(t) not in curr_keys and table_key(t) not in confirmed_tbl_renames
        ]
        for table in preserved_refs:
            for fk in (table.get("constraints") or {}).get("foreign_keys", []):
                old_key = (f"{fk['ref_schema']}." if fk.get("ref_schema") else "") + fk["ref_table"]
                if old_key in confirmed_tbl_renames:
                    new_key = confirmed_tbl_renames[old_key]["current"]
                    schema, _, name = new_key.rpartition(".")
                    fk["ref_schema"], fk["ref_table"] = schema or None, name
                fk["ref_columns"] = [
                    confirmed_col_renames.get((old_key, col), {}).get("current", col)
                    for col in fk["ref_columns"]
                ]
            for col in table.get("columns", []):
                ref = col.get("fk_ref")
                if ref:
                    old_key = (f"{ref['schema']}." if ref.get("schema") else "") + ref["table"]
                    ref["column"] = confirmed_col_renames.get((old_key, ref["column"]), {}).get(
                        "current", ref["column"]
                    )
                    if old_key in confirmed_tbl_renames:
                        schema, _, name = confirmed_tbl_renames[old_key]["current"].rpartition(".")
                        ref["schema"], ref["table"] = schema or None, name
        if preserved_refs:
            curr_for_qa = {
                **current_ir,
                "tables": [*current_ir.get("tables", []), *preserved_refs],
            }

    curr_qa = evaluate_qa(curr_for_qa, stage="design")
    if input_scope in {"partial", "unknown"}:
        preserved_keys = {table_key(t) for t in preserved_refs}
        curr_qa.errors = [
            e
            for e in curr_qa.errors
            if not (
                e.code in {"QA-ERD-COVERAGE", "QA-ERD-FK-COVERAGE"}
                and e.target.split("(", 1)[0] in preserved_keys
            )
        ]
    if not curr_qa.passed:
        errs = "; ".join(e.format_line() for e in curr_qa.errors)
        raise IRDiffError(f"Current IR failed design-stage QA: {errs}")

    prev_tables = {table_key(t): t for t in previous_ir.get("tables", [])}
    curr_tables = {table_key(t): t for t in current_ir.get("tables", [])}

    # Validate confirmed table renames reference actual previous & current tables
    rename_curr_targets: set[str] = set()
    for prev_k, entry in confirmed_tbl_renames.items():
        curr_k = str(entry["current"])
        if prev_k not in prev_tables:
            raise IRDiffError(f"Confirmed table rename source '{prev_k}' not in previous IR.")
        if curr_k not in curr_tables:
            raise IRDiffError(f"Confirmed table rename target '{curr_k}' not in current IR.")
        rename_curr_targets.add(curr_k)

    fk_deps = _merge_dependency_maps(
        _build_fk_dependency_map(previous_ir),
        _build_fk_dependency_map(current_ir),
    )

    raw_changes: list[dict[str, Any]] = []
    preserved_out_of_scope: list[str] = []
    preserved_out_of_scope_columns: list[str] = []
    affected_tables: set[str] = set()
    affected_modules: set[str] = set()
    is_partial_or_unknown = input_scope in {"partial", "unknown"}

    def _record(
        *,
        target_table: str | None,
        target_column: str | None,
        category: str,
        change_class: Literal["physical_schema", "metadata", "design_logic"],
        previous_value: Any,
        updated_value: Any,
        destructive: bool = False,
        potentially_breaking: bool = False,
        breaking_reason: str | None = None,
        confirmation_status: Literal["confirmed", "pending_confirmation"] = "confirmed",
        source_evidence: list[dict[str, Any]] | None = None,
    ) -> None:
        if target_table and target_column:
            target = f"{target_table}.{target_column}"
        elif target_table:
            target = target_table
        else:
            target = "ir.metadata"
        deps = fk_deps.get(target_table, []) if target_table else []
        entry = {
            "target_table": target_table,
            "target_column": target_column,
            "target": target,
            "category": category,
            "change_class": change_class,
            "previous_value": previous_value,
            "updated_value": updated_value,
            "destructive": destructive,
            "potentially_breaking": potentially_breaking,
            "breaking_reason": breaking_reason,
            "confirmation_status": confirmation_status,
            "source_evidence": source_evidence or [],
            "structural_dependencies": deps,
        }
        raw_changes.append(entry)
        if target_table:
            affected_tables.add(target_table)
            for dep in deps:
                affected_tables.add(dep)
            for tbl_map in (prev_tables, curr_tables):
                tbl_obj = tbl_map.get(target_table)
                if tbl_obj and tbl_obj.get("module"):
                    affected_modules.add(str(tbl_obj["module"]))
            for dep in deps:
                for tbl_map in (prev_tables, curr_tables):
                    dep_obj = tbl_map.get(dep)
                    if dep_obj and dep_obj.get("module"):
                        affected_modules.add(str(dep_obj["module"]))

    # 1. Global design metadata changes (non-schema)
    for field_name in ("target_dbms", "target_dbms_version"):
        if previous_ir.get(field_name) != current_ir.get(field_name):
            _record(
                target_table=None,
                target_column=None,
                category=f"metadata_{field_name}_changed",
                change_class="metadata",
                previous_value=previous_ir.get(field_name),
                updated_value=current_ir.get(field_name),
            )

    prev_meta = previous_ir.get("metadata") or {}
    curr_meta = current_ir.get("metadata") or {}
    for mkey in sorted(set(prev_meta) | set(curr_meta)):
        if prev_meta.get(mkey) != curr_meta.get(mkey):
            _record(
                target_table=None,
                target_column=None,
                category=f"metadata_{mkey}_changed",
                change_class="metadata",
                previous_value=prev_meta.get(mkey),
                updated_value=curr_meta.get(mkey),
            )

    prev_mods = {m["name"]: m.get("description") for m in previous_ir.get("modules") or []}
    curr_mods = {m["name"]: m.get("description") for m in current_ir.get("modules") or []}
    if prev_mods != curr_mods:
        _record(
            target_table=None,
            target_column=None,
            category="metadata_modules_changed",
            change_class="metadata",
            previous_value=prev_mods,
            updated_value=curr_mods,
        )

    # 2. Match tables across baseline and current IR (same key or confirmed rename)
    matched_pairs: list[tuple[str, str]] = []
    for prev_k in sorted(prev_tables):
        if prev_k in confirmed_tbl_renames:
            ren = confirmed_tbl_renames[prev_k]
            curr_k = str(ren["current"])
            _record(
                target_table=curr_k,
                target_column=None,
                category="table_renamed",
                change_class="physical_schema",
                previous_value=prev_k,
                updated_value=curr_k,
                destructive=False,
                potentially_breaking=True,
                breaking_reason=f"Table renamed '{prev_k}' -> '{curr_k}'; check FKs & queries.",
                confirmation_status="confirmed",
                source_evidence=curr_tables[curr_k].get("sources"),
            )
            matched_pairs.append((prev_k, curr_k))
        elif prev_k in curr_tables:
            matched_pairs.append((prev_k, prev_k))
        else:
            # Table present in baseline but absent in current_ir -> apply input_scope safeguard!
            if input_scope == "partial":
                preserved_out_of_scope.append(prev_k)
            elif input_scope == "unknown":
                preserved_out_of_scope.append(prev_k)
                unresolved_changes.append(
                    {
                        "kind": "absent_table_unknown_scope",
                        "target": prev_k,
                        "reason": (
                            f"Table '{prev_k}' is absent from current input, but input_scope is "
                            "'unknown'; absence does not imply deletion."
                        ),
                    }
                )
            else:  # full scope -> potential deletion candidate requiring explicit confirmation
                _record(
                    target_table=prev_k,
                    target_column=None,
                    category="table_removed_candidate",
                    change_class="physical_schema",
                    previous_value=prev_k,
                    updated_value=None,
                    destructive=True,
                    potentially_breaking=True,
                    breaking_reason=f"Table '{prev_k}' absent in full-scope input; confirm drop.",
                    confirmation_status="pending_confirmation",
                    source_evidence=prev_tables[prev_k].get("sources"),
                )
                unresolved_changes.append(
                    {
                        "kind": "unconfirmed_table_deletion",
                        "target": prev_k,
                        "reason": (
                            f"Potential deletion of table '{prev_k}' requires explicit "
                            "confirmation before destructive removal."
                        ),
                    }
                )

    for curr_k in sorted(curr_tables):
        if curr_k not in prev_tables and curr_k not in rename_curr_targets:
            _record(
                target_table=curr_k,
                target_column=None,
                category="table_added",
                change_class="physical_schema",
                previous_value=None,
                updated_value=curr_k,
                confirmation_status="confirmed",
                source_evidence=curr_tables[curr_k].get("sources"),
            )

    # 3. Compare matched tables (metadata, columns, keys, constraints, indexes, partitions, FDs)
    for prev_k, curr_k in matched_pairs:
        ptbl = prev_tables[prev_k]
        ctbl = curr_tables[curr_k]

        # Table-level metadata (in partial/unknown scope, blank/omitted notes preserve baseline)
        for mfield in ("module", "description", "manual_notes"):
            pval = ptbl.get(mfield) or ""
            cval = ctbl.get(mfield) or ""
            if is_partial_or_unknown and pval and not cval:
                continue
            if pval != cval:
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category=f"table_{mfield}_changed",
                    change_class="metadata",
                    previous_value=ptbl.get(mfield),
                    updated_value=ctbl.get(mfield),
                    source_evidence=ctbl.get("sources"),
                )

        # Columns (order-insensitive across column list, preserving exact names)
        pcols = {c["name"]: c for c in ptbl.get("columns", [])}
        ccols = {c["name"]: c for c in ctbl.get("columns", [])}

        renamed_col_targets: set[str] = set()
        col_pairs: list[tuple[str, str]] = []
        for pname in sorted(pcols):
            ren_key = (prev_k, pname)
            ren_key_curr = (curr_k, pname)
            ren_entry = confirmed_col_renames.get(ren_key) or confirmed_col_renames.get(
                ren_key_curr
            )
            if ren_entry:
                cname = str(ren_entry["current"])
                if cname not in ccols:
                    raise IRDiffError(
                        f"Confirmed column rename target '{curr_k}.{cname}' not in current IR."
                    )
                renamed_col_targets.add(cname)
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_renamed",
                    change_class="physical_schema",
                    previous_value=pname,
                    updated_value=cname,
                    potentially_breaking=True,
                    breaking_reason=f"Column renamed '{pname}' -> '{cname}'.",
                    confirmation_status="confirmed",
                    source_evidence=ccols[cname].get("sources"),
                )
                col_pairs.append((pname, cname))
            elif pname in ccols:
                col_pairs.append((pname, pname))
            elif input_scope == "partial":
                # Partial input omitting untouched columns in an existing table preserves baseline.
                preserved_out_of_scope_columns.append(f"{curr_k}.{pname}")
            elif input_scope == "unknown":
                preserved_out_of_scope_columns.append(f"{curr_k}.{pname}")
                unresolved_changes.append(
                    {
                        "kind": "absent_column_unknown_scope",
                        "target": f"{curr_k}.{pname}",
                        "reason": (
                            f"Column '{curr_k}.{pname}' is absent from unknown-scope input; "
                            "absence does not imply deletion."
                        ),
                    }
                )
            else:  # full scope -> destructive candidate requiring explicit approval
                _record(
                    target_table=curr_k,
                    target_column=pname,
                    category="column_removed_candidate",
                    change_class="physical_schema",
                    previous_value=pcols[pname]["data_type"],
                    updated_value=None,
                    destructive=True,
                    potentially_breaking=True,
                    breaking_reason=f"Column '{curr_k}.{pname}' removed; confirm destructive drop.",
                    confirmation_status="pending_confirmation",
                    source_evidence=pcols[pname].get("sources"),
                )
                unresolved_changes.append(
                    {
                        "kind": "unconfirmed_column_deletion",
                        "target": f"{curr_k}.{pname}",
                        "reason": (
                            f"Potential deletion of column '{curr_k}.{pname}' requires explicit "
                            "confirmation."
                        ),
                    }
                )

        for cname in sorted(ccols):
            if cname not in pcols and cname not in renamed_col_targets:
                new_col = ccols[cname]
                not_null_no_default = (
                    new_col.get("nullable") is False and new_col.get("default") is None
                )
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_added",
                    change_class="physical_schema",
                    previous_value=None,
                    updated_value={
                        "data_type": new_col["data_type"],
                        "nullable": new_col.get("nullable", True),
                        "default": new_col.get("default"),
                    },
                    potentially_breaking=not_null_no_default,
                    breaking_reason=(
                        "New NOT NULL column without default requires backfill on existing rows."
                        if not_null_no_default
                        else None
                    ),
                    source_evidence=new_col.get("sources"),
                )

        for pname, cname in col_pairs:
            pc = pcols[pname]
            cc = ccols[cname]
            previous_type, current_type = sql_data_type(pc), sql_data_type(cc)
            if previous_type != current_type:
                risky, reason = _assess_type_change_risk(previous_type, current_type)
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_type_changed",
                    change_class="physical_schema",
                    previous_value=previous_type,
                    updated_value=current_type,
                    potentially_breaking=risky,
                    breaking_reason=reason,
                    source_evidence=cc.get("sources"),
                )
            p_null = pc.get("nullable", True)
            c_null = cc.get("nullable", True)
            if p_null != c_null:
                tightened = bool(p_null) and not bool(c_null)
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_nullability_changed",
                    change_class="physical_schema",
                    previous_value=p_null,
                    updated_value=c_null,
                    potentially_breaking=tightened,
                    breaking_reason=(
                        "Column changed from nullable to NOT NULL; verify existing NULL values."
                        if tightened
                        else None
                    ),
                    source_evidence=cc.get("sources"),
                )
            if pc.get("default") != cc.get("default"):
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_default_changed",
                    change_class="physical_schema",
                    previous_value=pc.get("default"),
                    updated_value=cc.get("default"),
                    source_evidence=cc.get("sources"),
                )
            p_uq = bool(pc.get("unique", False))
            c_uq = bool(cc.get("unique", False))
            if p_uq != c_uq:
                added_uq = not p_uq and c_uq
                _record(
                    target_table=curr_k,
                    target_column=cname,
                    category="column_unique_changed",
                    change_class="physical_schema",
                    previous_value=p_uq,
                    updated_value=c_uq,
                    potentially_breaking=added_uq,
                    breaking_reason=(
                        "New UNIQUE requirement may fail if duplicate values exist."
                        if added_uq
                        else None
                    ),
                    source_evidence=cc.get("sources"),
                )
            for cmfield in ("description", "manual_notes", "input_required", "input_filter"):
                if (pc.get(cmfield) or "") != (cc.get(cmfield) or ""):
                    _record(
                        target_table=curr_k,
                        target_column=cname,
                        category=f"column_{cmfield}_changed",
                        change_class="metadata",
                        previous_value=pc.get(cmfield),
                        updated_value=cc.get(cmfield),
                        source_evidence=cc.get("sources"),
                    )

        # Primary key (order-sensitive!)
        prev_pk = _effective_pk_list(ptbl)
        curr_pk = _effective_pk_list(ctbl)
        if prev_pk != curr_pk:
            _record(
                target_table=curr_k,
                target_column=None,
                category="primary_key_changed",
                change_class="physical_schema",
                previous_value=prev_pk,
                updated_value=curr_pk,
                potentially_breaking=True,
                breaking_reason=f"Primary key changed {prev_pk} -> {curr_pk}.",
                source_evidence=ctbl.get("sources"),
            )

        # Foreign keys (order-insensitive across FKs, order-sensitive within column tuples!)
        prev_fks = {_canonical_fk_tuple(fk): fk for fk in extract_table_foreign_keys(ptbl)}
        curr_fks = {_canonical_fk_tuple(fk): fk for fk in extract_table_foreign_keys(ctbl)}
        if not is_partial_or_unknown:
            for fk_sig in sorted(set(prev_fks) - set(curr_fks)):
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="foreign_key_removed",
                    change_class="physical_schema",
                    previous_value=prev_fks[fk_sig],
                    updated_value=None,
                    potentially_breaking=True,
                    breaking_reason="Foreign key constraint removed; verify referential integrity.",
                    source_evidence=ctbl.get("sources"),
                )
        for fk_sig in sorted(set(curr_fks) - set(prev_fks)):
            _record(
                target_table=curr_k,
                target_column=None,
                category="foreign_key_added",
                change_class="physical_schema",
                previous_value=None,
                updated_value=curr_fks[fk_sig],
                potentially_breaking=True,
                breaking_reason="New foreign key constraint may fail if orphan rows exist.",
                source_evidence=ctbl.get("sources"),
            )

        # Unique constraints (order-insensitive across constraints, order-sensitive columns!)
        prev_uqs = {tuple(u["columns"]): u for u in _canonical_unique_list(ptbl)}
        curr_uqs = {tuple(u["columns"]): u for u in _canonical_unique_list(ctbl)}
        if not is_partial_or_unknown:
            for uq_cols in sorted(set(prev_uqs) - set(curr_uqs)):
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="unique_constraint_removed",
                    change_class="physical_schema",
                    previous_value=prev_uqs[uq_cols],
                    updated_value=None,
                    source_evidence=ctbl.get("sources"),
                )
        for uq_cols in sorted(set(curr_uqs) - set(prev_uqs)):
            _record(
                target_table=curr_k,
                target_column=None,
                category="unique_constraint_added",
                change_class="physical_schema",
                previous_value=None,
                updated_value=curr_uqs[uq_cols],
                potentially_breaking=True,
                breaking_reason="New UNIQUE constraint may fail if duplicate tuples exist.",
                source_evidence=ctbl.get("sources"),
            )

        # Check constraints (order-insensitive across constraints)
        prev_chks = {c["expression"]: c for c in _canonical_check_list(ptbl)}
        curr_chks = {c["expression"]: c for c in _canonical_check_list(ctbl)}
        if not is_partial_or_unknown:
            for expr in sorted(set(prev_chks) - set(curr_chks)):
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="check_constraint_removed",
                    change_class="physical_schema",
                    previous_value=prev_chks[expr],
                    updated_value=None,
                    source_evidence=ctbl.get("sources"),
                )
        for expr in sorted(set(curr_chks) - set(prev_chks)):
            _record(
                target_table=curr_k,
                target_column=None,
                category="check_constraint_added",
                change_class="physical_schema",
                previous_value=None,
                updated_value=curr_chks[expr],
                potentially_breaking=True,
                breaking_reason=f"New CHECK constraint '{expr}' may reject existing rows.",
                source_evidence=ctbl.get("sources"),
            )

        # Indexes (order-insensitive across index names, order-sensitive for index columns!)
        prev_idxs = _canonical_indexes_map(ptbl)
        curr_idxs = _canonical_indexes_map(ctbl)
        if not is_partial_or_unknown:
            for idx_name in sorted(set(prev_idxs) - set(curr_idxs)):
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="index_removed",
                    change_class="physical_schema",
                    previous_value=prev_idxs[idx_name],
                    updated_value=None,
                    source_evidence=ctbl.get("sources"),
                )
        for idx_name in sorted(set(curr_idxs) - set(prev_idxs)):
            new_idx = curr_idxs[idx_name]
            _record(
                target_table=curr_k,
                target_column=None,
                category="index_added",
                change_class="physical_schema",
                previous_value=None,
                updated_value=new_idx,
                potentially_breaking=bool(new_idx["unique"]),
                breaking_reason=(
                    "New UNIQUE index may fail if duplicate values exist."
                    if new_idx["unique"]
                    else None
                ),
                source_evidence=ctbl.get("sources"),
            )
        for idx_name in sorted(set(prev_idxs) & set(curr_idxs)):
            if prev_idxs[idx_name] != curr_idxs[idx_name]:
                became_unique = not prev_idxs[idx_name]["unique"] and curr_idxs[idx_name]["unique"]
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="index_changed",
                    change_class="physical_schema",
                    previous_value=prev_idxs[idx_name],
                    updated_value=curr_idxs[idx_name],
                    potentially_breaking=became_unique,
                    breaking_reason=(
                        "Index changed to UNIQUE; verify duplicate values."
                        if became_unique
                        else None
                    ),
                    source_evidence=ctbl.get("sources"),
                )

        # Physical database partition (order-sensitive key_columns!)
        prev_part = _canonical_partition(ptbl)
        curr_part = _canonical_partition(ctbl)
        if prev_part != curr_part and not (is_partial_or_unknown and curr_part is None):
            if prev_part is None:
                p_cat = "partition_added"
            elif curr_part is None:
                p_cat = "partition_removed"
            else:
                p_cat = "partition_changed"
            _record(
                target_table=curr_k,
                target_column=None,
                category=p_cat,
                change_class="physical_schema",
                previous_value=prev_part,
                updated_value=curr_part,
                potentially_breaking=True,
                breaking_reason="Physical partition strategy/keys changed; table rebuild required.",
                source_evidence=ctbl.get("sources"),
            )

        # Functional dependencies (order-insensitive)
        if ptbl.get("triggers", []) != ctbl.get("triggers", []) and (
            not is_partial_or_unknown or "triggers" in ctbl
        ):
            _record(
                target_table=curr_k,
                target_column=None,
                category="triggers_changed",
                change_class="physical_schema",
                previous_value=ptbl.get("triggers", []),
                updated_value=ctbl.get("triggers", []),
                potentially_breaking=True,
                breaking_reason="Trigger behavior changed; verify business side effects.",
            )
        prev_fds = _canonical_fds(ptbl)
        curr_fds = _canonical_fds(ctbl)
        if not is_partial_or_unknown:
            for det, dep in sorted(prev_fds - curr_fds):
                _record(
                    target_table=curr_k,
                    target_column=None,
                    category="functional_dependency_removed",
                    change_class="design_logic",
                    previous_value={"determinant": list(det), "dependent": list(dep)},
                    updated_value=None,
                    source_evidence=ctbl.get("sources"),
                )
        for det, dep in sorted(curr_fds - prev_fds):
            _record(
                target_table=curr_k,
                target_column=None,
                category="functional_dependency_added",
                change_class="design_logic",
                previous_value=None,
                updated_value={"determinant": list(det), "dependent": list(dep)},
                source_evidence=ctbl.get("sources"),
            )

    if previous_ir.get("auto_codes", []) != current_ir.get("auto_codes", []) and (
        not is_partial_or_unknown or "auto_codes" in current_ir
    ):
        _record(
            target_table=None,
            target_column=None,
            category="auto_codes_changed",
            change_class="design_logic",
            previous_value=previous_ir.get("auto_codes", []),
            updated_value=current_ir.get("auto_codes", []),
            potentially_breaking=True,
            breaking_reason="Business code generation changed.",
        )

    # Sort deterministically and assign stable sequential IDs.
    raw_changes.sort(
        key=lambda c: (
            c["target_table"] or "",
            c["target_column"] or "",
            c["category"],
        )
    )
    changes: list[dict[str, Any]] = []
    for idx, chg in enumerate(raw_changes, start=1):
        changes.append({"change_id": f"CHG-{idx:03d}", **chg})

    breaking_changes = [c for c in changes if c["potentially_breaking"]]
    physical_changes = [c for c in changes if c["change_class"] == "physical_schema"]
    metadata_changes = [c for c in changes if c["change_class"] == "metadata"]

    return {
        "diff_version": DIFF_VERSION,
        "base_version": str((previous_ir.get("metadata") or {}).get("version") or "unknown"),
        "target_version": str((current_ir.get("metadata") or {}).get("version") or "unknown"),
        "input_scope": input_scope,
        "scoped_modules": sorted(set(scoped_modules or [])),
        "scoped_tables": sorted(set(scoped_tables or [])),
        "summary": {
            "total_changes": len(changes),
            "physical_schema_changes": len(physical_changes),
            "metadata_only_changes": len(metadata_changes),
            "potentially_breaking_changes": len(breaking_changes),
            "destructive_candidates": sum(1 for c in changes if c["destructive"]),
            "unresolved_changes": len(unresolved_changes),
            "preserved_out_of_scope_tables": len(preserved_out_of_scope),
            "preserved_out_of_scope_columns": len(preserved_out_of_scope_columns),
        },
        "affected_modules": sorted(affected_modules),
        "affected_tables": sorted(affected_tables),
        "preserved_out_of_scope_tables": sorted(preserved_out_of_scope),
        "preserved_out_of_scope_columns": sorted(preserved_out_of_scope_columns),
        "structural_dependencies": {t: fk_deps[t] for t in sorted(affected_tables) if t in fk_deps},
        "application_dependencies_note": (
            "Structural FK dependencies are derived deterministically from IR only; "
            "application queries, views, jobs, and downstream consumers require AI/human review."
        ),
        "changes": changes,
        "breaking_changes": breaking_changes,
        "unresolved_changes": unresolved_changes,
    }


def plan_selective_erd_updates(
    previous_ir: dict[str, Any] | None,
    updated_ir: dict[str, Any],
    *,
    brand_profile: dict[str, Any] | None = None,
    layout_config: dict[str, Any] | None = None,
    renderer_version: str | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Classify each ERD in `updated_ir` as `reuse` vs `regenerate` using ERD fingerprints."""
    prev_by_id = {
        str(d.get("id")): d for d in ((previous_ir or {}).get("erd_diagrams") or []) if d.get("id")
    }

    reusable: list[dict[str, Any]] = []
    regenerate: list[dict[str, Any]] = []

    for erd in updated_ir.get("erd_diagrams") or []:
        erd_id = str(erd.get("id") or "<unknown>")
        expected_fp = compute_erd_fingerprint(
            updated_ir,
            erd,
            brand_profile=brand_profile,
            layout_config=layout_config,
            renderer_version=renderer_version,
        )
        candidate = prev_by_id.get(erd_id) or erd
        can_reuse, reason = can_reuse_erd_artifact(
            candidate, expected_fp, workspace_root=workspace_root
        )
        if (
            len(updated_ir.get("erd_diagrams", [])) != 1
            or erd.get("level") != 1
            or erd.get("diagram_type") != "db-schema"
            or erd.get("stub_tables")
            or set(erd.get("tables", [])) != {table_key(t) for t in updated_ir["tables"]}
        ):
            can_reuse, reason = False, "requires_single_complete_overall_erd"
        entry = {
            "id": erd_id,
            "level": erd.get("level"),
            "module": erd.get("module"),
            "expected_fingerprint": expected_fp,
            "previous_fingerprint": candidate.get("content_hash"),
            "image_path": candidate.get("image_path"),
            "reason": reason,
        }
        if can_reuse:
            reusable.append(entry)
        else:
            regenerate.append(entry)

    return {
        "reusable": reusable,
        "regenerate": regenerate,
    }


def diff_and_merge_ir(
    prev_ir: dict[str, Any],
    new_ir: dict[str, Any],
    input_scope: InputScope = "unknown",
    renames: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Backward-compatible wrapper returning a copy of `new_ir` with `diff` populated."""
    report = diff_ir(prev_ir, new_ir, input_scope=input_scope, renames=renames)
    merged = json.loads(json.dumps(new_ir))
    merged["diff"] = {
        "base_version": report["base_version"],
        "target_version": report["target_version"],
        "input_scope": report["input_scope"],
        "scoped_modules": report["scoped_modules"],
        "scoped_tables": report["scoped_tables"],
        "changes": report["changes"],
        "breaking_changes": report["breaking_changes"],
        "unresolved_changes": report["unresolved_changes"],
        "affected_modules": report["affected_modules"],
        "affected_tables": report["affected_tables"],
    }
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deterministically compare previous and updated Design IR JSON files."
    )
    parser.add_argument(
        "--previous",
        "--prev",
        dest="previous",
        required=True,
        type=Path,
        help="Baseline (previous) Design IR JSON path",
    )
    parser.add_argument(
        "--current",
        "--new",
        dest="current",
        required=True,
        type=Path,
        help="Updated (current) Design IR JSON path",
    )
    parser.add_argument(
        "--scope",
        default="unknown",
        choices=["full", "partial", "unknown"],
        help="Update input scope: 'full', 'partial', or 'unknown' (default: unknown)",
    )
    parser.add_argument(
        "--renames",
        type=Path,
        default=None,
        help="Optional JSON file declaring explicit confirmed/ambiguous rename correspondences",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output diff report JSON path",
    )
    parser.add_argument("--scoped-modules", nargs="*", default=None)
    parser.add_argument("--scoped-tables", nargs="*", default=None)
    args = parser.parse_args()

    try:
        prev_ir = load_json(args.previous)
        curr_ir = load_json(args.current)
        rename_spec = load_json(args.renames) if args.renames else None
        report = diff_ir(
            prev_ir,
            curr_ir,
            input_scope=args.scope,
            renames=rename_spec,
            scoped_modules=args.scoped_modules,
            scoped_tables=args.scoped_tables,
        )
        out_path = save_json(report, args.output)
    except (IRDiffError, OSError, ValueError, KeyError, TypeError) as exc:
        print(
            json.dumps({"error": "DIFF-INPUT", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)

    s = report["summary"]
    print(
        f"Diff complete (scope={report['input_scope']}, total={s['total_changes']}, "
        f"physical={s['physical_schema_changes']}, metadata={s['metadata_only_changes']}, "
        f"breaking={s['potentially_breaking_changes']}, "
        f"unresolved={s['unresolved_changes']}) -> {out_path}"
    )


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
