"""Shared helpers for IR JSON I/O, hashing, ERD fingerprinting, and schema validation."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "assets" / "ir.schema.json"


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a UTF-8 JSON file into a dictionary."""
    with Path(path).open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def save_json(data: dict[str, Any], path: str | Path) -> Path:
    """Write a dictionary to a UTF-8 JSON file, creating parent directories."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return out_path


def compute_content_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for any JSON-serializable payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_file_sha256(path: str | Path) -> str:
    """Return a deterministic SHA-256 hex digest of a file's raw bytes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def format_table_ref(schema: str | None, table_name: str) -> str:
    """Return canonical `schema.table` when schema is set, otherwise `table`."""
    if isinstance(schema, str) and schema.strip():
        return f"{schema.strip()}.{table_name.strip()}"
    return table_name.strip()


def table_key(table: dict[str, Any]) -> str:
    """Return canonical table identifier (`schema.table` or `table` when schema is unset)."""
    return format_table_ref(table.get("schema"), str(table["name"]))


def column_key(table: dict[str, Any], column: dict[str, Any]) -> str:
    """Return canonical `schema.table.column` (or `table.column`) key."""
    return f"{table_key(table)}.{column['name']}"


def validate_ir_schema(ir: dict[str, Any], schema_path: Path = DEFAULT_SCHEMA_PATH) -> None:
    """Validate an IR dictionary against `assets/ir.schema.json`."""
    import jsonschema

    schema = load_json(schema_path)
    jsonschema.validate(instance=ir, schema=schema)


def extract_table_foreign_keys(table: dict[str, Any]) -> list[dict[str, Any]]:
    """Return normalized declared FK relationships for a table (never inferred by column names)."""
    fks: list[dict[str, Any]] = []
    constraints = table.get("constraints") or {}
    for fk in constraints.get("foreign_keys") or []:
        cols = list(fk.get("columns") or [])
        ref_cols = list(fk.get("ref_columns") or [])
        ref_tkey = format_table_ref(fk.get("ref_schema"), str(fk["ref_table"]))
        fks.append(
            {
                "name": fk.get("name"),
                "columns": cols,
                "ref_table": ref_tkey,
                "ref_columns": ref_cols,
                "on_delete": fk.get("on_delete"),
                "on_update": fk.get("on_update"),
                **({"logical_only": True} if fk.get("logical_only") else {}),
                **({"cardinality": fk["cardinality"]} if fk.get("cardinality") else {}),
            }
        )

    for col in table.get("columns", []):
        fk_ref = col.get("fk_ref")
        if fk_ref:
            ref_tkey = format_table_ref(fk_ref.get("schema"), str(fk_ref["table"]))
            if any(
                fk["columns"] == [col["name"]]
                and fk["ref_table"] == ref_tkey
                and fk["ref_columns"] == [str(fk_ref["column"])]
                for fk in fks
            ):
                continue
            fks.append(
                {
                    "name": None,
                    "columns": [col["name"]],
                    "ref_table": ref_tkey,
                    "ref_columns": [str(fk_ref["column"])],
                    "on_delete": fk_ref.get("on_delete"),
                    "on_update": fk_ref.get("on_update"),
                    **({"logical_only": True} if fk_ref.get("logical_only") else {}),
                }
            )
    return fks


def extract_table_pk_columns(table: dict[str, Any]) -> list[str]:
    """Return authoritative PK column list (`constraints.primary_key` takes precedence)."""
    pk = (table.get("constraints") or {}).get("primary_key")
    if isinstance(pk, dict) and pk.get("columns"):
        return list(pk["columns"])
    return [c["name"] for c in table.get("columns", []) if c.get("is_pk")]


def format_data_type(column: dict[str, Any]) -> str:
    """Present exact input/confirmed SQL types; keep unbounded Sheet types bare."""
    dtype = str(column.get("data_type") or "chưa cấp").strip()
    if re.search(r"\([^)]*\)", dtype):
        return dtype
    base = dtype.lower()
    precision, scale = column.get("precision"), column.get("scale")
    if base in {"decimal", "numeric", "number"}:
        if precision is not None and scale is not None:
            return f"{dtype}({precision},{scale})"
        if precision is not None:
            return f"{dtype}({precision})"
        return dtype
    length = column.get("length")
    if (
        base
        in {
            "char",
            "varchar",
            "nchar",
            "nvarchar",
            "character varying",
            "character",
            "binary",
            "varbinary",
            "varchar2",
            "nvarchar2",
        }
        and length is not None
    ):
        return f"{dtype}({length})"
    return dtype


def build_revision_entry(
    *,
    mode: str,
    operation_date: str,
    changes: list[str] | None = None,
    old_version: str | None = None,
    new_version: str | None = None,
    change_source: str | None = None,
    sheet_revision_id: str | None = None,
    sheet_modified_time: str | None = None,
) -> dict[str, str]:
    """Create a row without mutating history or manufacturing a document version.

    The caller supplies the actual operation date in the user's timezone. This
    date is not a sign-off date. Changes are concise business descriptions, not SQL.
    """
    if mode not in {"create", "update"}:
        raise ValueError("mode must be create or update")
    if not operation_date.strip():
        raise ValueError("operation_date must be the actual operation date")
    clean_changes = [str(c).strip().lstrip("- ") for c in (changes or []) if str(c).strip()]
    if mode == "update" and not clean_changes:
        raise ValueError("An update revision requires at least one actual change")
    entry: dict[str, str] = {
        "change_date": operation_date,
        "change_location": "Tạo mới" if mode == "create" else "Chỉnh sửa",
        "change_type": "A" if mode == "create" else "M",
        "change_source": "N/A" if mode == "create" else (change_source or "N/A"),
        "old_version": "N/A" if mode == "create" else (old_version or "N/A"),
        "change_desc": "Tạo mới"
        if mode == "create"
        else "\n".join(f"- {change}" for change in clean_changes),
        "new_version": new_version or "N/A",
    }
    if sheet_revision_id:
        entry["sheet_revision_id"] = sheet_revision_id
    if sheet_modified_time:
        entry["sheet_modified_time"] = sheet_modified_time
    return entry


def relationship_multiplicity(table: dict[str, Any], fk: dict[str, Any]) -> dict[str, str]:
    """Derive maxima/child-to-parent optionality from physical keys/nullability.

    A mandatory FK never establishes that every parent must have a child.
    """
    cols = set(fk["columns"])
    lookup = {c["name"]: c for c in table.get("columns", [])}
    nulls = [lookup.get(name, {}).get("nullable") for name in cols]
    parent_count = (
        "1"
        if nulls and all(n is False for n in nulls)
        else ("0..1" if any(n is True for n in nulls) else "unknown")
    )
    keys = [set(extract_table_pk_columns(table))]
    keys.extend(
        set(u.get("columns") or [])
        for u in (table.get("constraints") or {}).get("unique_constraints") or []
    )
    keys.extend({c["name"]} for c in table.get("columns", []) if c.get("unique"))
    unique_fk = any(key and key <= cols for key in keys)
    return {
        "referenced_per_source": parent_count,
        "sources_per_referenced": "0..1" if unique_fk else "0..N",
    }


def sql_data_type(column: dict[str, Any]) -> str:
    """Combine supplied SQL bounds for validation/diffing, without display markers."""
    dtype = column["data_type"].strip()
    if "(" in dtype:
        return dtype
    base = dtype.lower()
    if base in {"decimal", "numeric", "number"} and column.get("precision") is not None:
        params = str(column["precision"])
        if column.get("scale") is not None:
            params += f",{column['scale']}"
        return f"{dtype}({params})"
    if (
        base
        in {
            "char",
            "varchar",
            "nchar",
            "nvarchar",
            "character varying",
            "character",
            "binary",
            "varbinary",
            "varchar2",
            "nvarchar2",
        }
        and column.get("length") is not None
    ):
        return f"{dtype}({column['length']})"
    return dtype


def project_erd_scope(ir: dict[str, Any], erd_entry: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic, read-only Design IR projection for a single ERD entry.

    Both levels project every field and supplied type bound. Legacy Level 2/stub
    entries can still be inspected for baseline reconstruction, but delivery
    requires one complete Level 1 overview without stubs.
    """
    tables_by_key = {table_key(t): t for t in ir.get("tables", [])}
    level = int(erd_entry.get("level", 2))
    full_refs = sorted(set(erd_entry.get("tables") or []))
    stub_refs = sorted(set(erd_entry.get("stub_tables") or []))

    full_tables_proj: list[dict[str, Any]] = []
    for tkey in full_refs:
        tbl = tables_by_key.get(tkey)
        if not tbl:
            continue
        full_tables_proj.append(
            {
                "table_key": tkey,
                "module": tbl.get("module"),
                "is_stub": False,
                "columns": [
                    {
                        "name": c["name"],
                        "data_type": c["data_type"],
                        "data_type_with_length": format_data_type(c),
                        "nullable": c.get("nullable"),
                        "unique": c.get("unique"),
                        "is_pk": c.get("is_pk"),
                        "is_fk": c.get("is_fk"),
                        "fk_ref": c.get("fk_ref"),
                    }
                    for c in tbl.get("columns", [])
                ],
                "pk_columns": extract_table_pk_columns(tbl),
                "foreign_keys": [
                    {**fk, "multiplicity": relationship_multiplicity(tbl, fk)}
                    for fk in extract_table_foreign_keys(tbl)
                ],
                "unique_constraints": (tbl.get("constraints") or {}).get("unique_constraints")
                or [],
                "indexes": [
                    {
                        "name": idx["name"],
                        "columns": idx.get("columns") or [],
                        "unique": idx.get("unique", False),
                    }
                    for idx in tbl.get("indexes") or []
                ],
            }
        )

    stub_tables_proj: list[dict[str, Any]] = []
    for tkey in stub_refs:
        tbl = tables_by_key.get(tkey)
        if not tbl:
            continue
        pk_set = set(extract_table_pk_columns(tbl))
        stub_cols = [
            {
                "name": c["name"],
                "data_type": c["data_type"],
                "is_pk": c["name"] in pk_set,
                "unique": bool(c.get("unique")),
            }
            for c in tbl.get("columns", [])
            if c["name"] in pk_set or c.get("unique")
        ]
        stub_tables_proj.append(
            {
                "table_key": tkey,
                "module": tbl.get("module"),
                "is_stub": True,
                "key_columns": stub_cols,
            }
        )

    return {
        "level": level,
        "tables": full_tables_proj,
        "stub_tables": stub_tables_proj,
    }


def compute_erd_fingerprint(
    ir: dict[str, Any],
    erd_entry: dict[str, Any],
    *,
    brand_profile: dict[str, Any] | None = None,
    layout_config: dict[str, Any] | None = None,
    renderer_version: str | None = None,
) -> str:
    """Compute a deterministic fingerprint covering IR scope, styling, layout, and renderer."""
    payload = {
        "id": erd_entry.get("id"),
        "level": erd_entry.get("level"),
        "diagram_type": erd_entry.get("diagram_type"),
        "module": erd_entry.get("module"),
        "title": erd_entry.get("title"),
        "caption": erd_entry.get("caption"),
        "scope": project_erd_scope(ir, erd_entry),
        "brand_profile": brand_profile if brand_profile is not None else ir.get("brand_profile"),
        "layout_config": layout_config if layout_config is not None else ir.get("layout_config"),
        "renderer_version": renderer_version
        or erd_entry.get("renderer_version")
        or (ir.get("layout_config") or {}).get("renderer_version"),
    }
    return compute_content_hash(payload)


def resolve_workspace_path(
    raw_path: str | Path,
    workspace_root: Path | None = None,
) -> Path:
    """Resolve an artifact path relative to `workspace_root` when non-anchored.

    Relative paths resolve against `workspace_root` when provided; absolute or
    drive/root-anchored paths are preserved as-is. Callers must still verify
    boundary containment via `is_safe_workspace_path` before reading or writing.
    """
    candidate = Path(str(raw_path).replace("\\", "/"))
    if (
        workspace_root is not None
        and not candidate.is_absolute()
        and not candidate.drive
        and not candidate.root
    ):
        return Path(workspace_root).resolve() / candidate
    return candidate


def is_safe_workspace_path(path: Path, workspace_root: Path | None) -> bool:
    """Verify `path` resolves inside `workspace_root` when a workspace boundary is given.

    Resolves both paths fully so parent traversals (`..`), symlinks, and
    junctions escaping `workspace_root` are rejected.
    """
    workspace_root = workspace_root or Path.cwd()
    try:
        candidate = resolve_workspace_path(path, workspace_root)
        candidate.resolve().relative_to(Path(workspace_root).resolve())
        return True
    except (ValueError, OSError, RuntimeError):
        return False


def can_reuse_erd_artifact(
    erd_entry: dict[str, Any],
    expected_fingerprint: str,
    *,
    workspace_root: Path | None = None,
) -> tuple[bool, str]:
    """Return `(True, 'reusable')` only if fingerprint matches and artifacts exist and validate."""
    recorded_hash = erd_entry.get("content_hash")
    if not recorded_hash or recorded_hash != expected_fingerprint:
        return False, "content_hash_mismatch"

    image_raw = erd_entry.get("image_path")
    if not image_raw:
        return False, "missing_image_path"

    img_path = resolve_workspace_path(image_raw, workspace_root)
    if not is_safe_workspace_path(img_path, workspace_root):
        return False, "image_path_outside_workspace"
    if not img_path.is_file():
        return False, "image_file_missing"

    spec_raw = erd_entry.get("spec_path")
    if spec_raw:
        spec_path = resolve_workspace_path(spec_raw, workspace_root)
        if not is_safe_workspace_path(spec_path, workspace_root):
            return False, "spec_path_outside_workspace"
        if not spec_path.is_file():
            return False, "spec_file_missing"

    try:
        from PIL import Image, UnidentifiedImageError

        with Image.open(img_path) as img:
            if img.width * img.height > 64_000_000:
                return False, "png_pixel_budget_exceeded"
            img.verify()
        with Image.open(img_path) as img:
            if img.format != "PNG":
                return False, f"unexpected_image_format:{img.format}"
            w, h = img.size
            if w <= 0 or h <= 0:
                return False, "non_positive_dimensions"
    except (
        ImportError,
        OSError,
        UnidentifiedImageError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        return False, f"invalid_png:{exc}"

    return True, "reusable"


def main() -> None:
    """Expose maintained helpers without asking users to write Python glue."""
    import argparse
    import sys

    import jsonschema

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    content_hash = commands.add_parser("hash")
    content_hash.add_argument("--input", required=True, type=Path)
    fingerprints = commands.add_parser("fingerprints")
    fingerprints.add_argument("--ir", required=True, type=Path)
    plan = commands.add_parser("plan-erd")
    plan.add_argument("--ir", required=True, type=Path)
    plan.add_argument("--previous", type=Path)
    plan.add_argument("--workspace-root", type=Path, default=Path.cwd())
    revision = commands.add_parser("revision")
    revision.add_argument("--mode", required=True, choices=["create", "update"])
    revision.add_argument("--operation-date", required=True)
    revision.add_argument("--change", action="append", default=[])
    revision.add_argument("--old-version")
    revision.add_argument("--new-version")
    for command in (content_hash, fingerprints, plan, revision):
        command.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "hash":
            result = {"sha256": compute_content_hash(load_json(args.input))}
        elif args.command == "revision":
            result = build_revision_entry(
                mode=args.mode,
                operation_date=args.operation_date,
                changes=args.change,
                old_version=args.old_version,
                new_version=args.new_version,
            )
        else:
            ir = load_json(args.ir)
            validate_ir_schema(ir)
            if args.command == "fingerprints":
                result = {
                    d["id"]: compute_erd_fingerprint(ir, d) for d in ir.get("erd_diagrams", [])
                }
            else:
                from scripts.diff_ir import plan_selective_erd_updates

                result = plan_selective_erd_updates(
                    load_json(args.previous) if args.previous else None,
                    ir,
                    workspace_root=args.workspace_root,
                )
        if args.output:
            save_json(result, args.output)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (
        OSError,
        ValueError,
        KeyError,
        jsonschema.ValidationError,
        jsonschema.SchemaError,
    ) as exc:
        print(
            json.dumps({"error": "IR-HELPER", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(REPO_ROOT))
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    main()
