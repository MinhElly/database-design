"""Shared helpers for IR JSON I/O, hashing, ERD fingerprinting, and schema validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "assets" / "ir.schema.json"


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a UTF-8 JSON file into a dictionary."""
    with Path(path).open("r", encoding="utf-8") as fh:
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
    covered_cols: set[str] = set()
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
            }
        )
        covered_cols.update(cols)

    for col in table.get("columns", []):
        if col["name"] in covered_cols:
            continue
        fk_ref = col.get("fk_ref")
        if fk_ref:
            ref_tkey = format_table_ref(fk_ref.get("schema"), str(fk_ref["table"]))
            fks.append(
                {
                    "name": None,
                    "columns": [col["name"]],
                    "ref_table": ref_tkey,
                    "ref_columns": [str(fk_ref["column"])],
                    "on_delete": fk_ref.get("on_delete"),
                    "on_update": fk_ref.get("on_update"),
                }
            )
    return fks


def extract_table_pk_columns(table: dict[str, Any]) -> list[str]:
    """Return authoritative PK column list (`constraints.primary_key` takes precedence)."""
    pk = (table.get("constraints") or {}).get("primary_key")
    if isinstance(pk, dict) and pk.get("columns"):
        return list(pk["columns"])
    return [c["name"] for c in table.get("columns", []) if c.get("is_pk")]


def project_erd_scope(ir: dict[str, Any], erd_entry: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic, read-only Design IR projection for a single ERD entry.

    Level 1 projects modules, table identities, and declared relationships.
    Level 2 projects full table/column/key/index definitions for `tables` and
    key-only stub definitions for `stub_tables`.
    """
    tables_by_key = {table_key(t): t for t in ir.get("tables", [])}
    level = int(erd_entry.get("level", 2))
    full_refs = sorted(set(erd_entry.get("tables") or []))
    stub_refs = sorted(set(erd_entry.get("stub_tables") or []))

    if level == 1:
        overview_tables: list[dict[str, Any]] = []
        for tkey in full_refs:
            tbl = tables_by_key.get(tkey)
            if not tbl:
                continue
            overview_tables.append(
                {
                    "table_key": tkey,
                    "module": tbl.get("module"),
                    "pk_columns": extract_table_pk_columns(tbl),
                    "foreign_keys": extract_table_foreign_keys(tbl),
                }
            )
        return {
            "level": 1,
            "modules": sorted(
                [
                    {"name": m["name"], "description": m.get("description")}
                    for m in ir.get("modules") or []
                ],
                key=lambda m: m["name"],
            ),
            "tables": overview_tables,
        }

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
                        "nullable": c.get("nullable"),
                        "unique": c.get("unique"),
                        "is_pk": c.get("is_pk"),
                        "is_fk": c.get("is_fk"),
                        "fk_ref": c.get("fk_ref"),
                    }
                    for c in tbl.get("columns", [])
                ],
                "pk_columns": extract_table_pk_columns(tbl),
                "foreign_keys": extract_table_foreign_keys(tbl),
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
        "level": 2,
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
        "brand_profile": brand_profile,
        "layout_config": layout_config,
        "renderer_version": renderer_version,
    }
    return compute_content_hash(payload)


def is_safe_workspace_path(path: Path, workspace_root: Path | None) -> bool:
    """Verify `path` resolves inside `workspace_root` when a workspace boundary is given."""
    if workspace_root is None:
        return True
    try:
        path.resolve().relative_to(workspace_root.resolve())
        return True
    except ValueError:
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

    img_path = Path(str(image_raw))
    if not is_safe_workspace_path(img_path, workspace_root):
        return False, "image_path_outside_workspace"
    if not img_path.is_file():
        return False, "image_file_missing"

    spec_raw = erd_entry.get("spec_path")
    if spec_raw:
        spec_path = Path(str(spec_raw))
        if not is_safe_workspace_path(spec_path, workspace_root):
            return False, "spec_path_outside_workspace"
        if not spec_path.is_file():
            return False, "spec_file_missing"

    try:
        from PIL import Image, UnidentifiedImageError

        with Image.open(img_path) as img:
            img.verify()
        with Image.open(img_path) as img:
            if img.format != "PNG":
                return False, f"unexpected_image_format:{img.format}"
            w, h = img.size
            if w <= 0 or h <= 0:
                return False, "non_positive_dimensions"
    except (ImportError, OSError, UnidentifiedImageError, ValueError) as exc:
        return False, f"invalid_png:{exc}"

    return True, "reusable"
