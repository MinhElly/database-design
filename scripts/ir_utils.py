"""Shared helpers for loading, saving, hashing, and validating TKCSDL IR JSON."""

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


def table_key(table: dict[str, Any]) -> str:
    """Return canonical `schema.table` key."""
    return f"{table.get('schema', 'public')}.{table['name']}"


def column_key(table: dict[str, Any], column: dict[str, Any]) -> str:
    """Return canonical `schema.table.column` key."""
    return f"{table_key(table)}.{column['name']}"


def validate_ir_schema(ir: dict[str, Any], schema_path: Path = DEFAULT_SCHEMA_PATH) -> None:
    """Validate an IR dictionary against `assets/ir.schema.json`."""
    import jsonschema

    schema = load_json(schema_path)
    jsonschema.validate(instance=ir, schema=schema)
