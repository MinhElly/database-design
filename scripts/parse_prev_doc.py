"""Parse a previous TKCSDL .docx document back into IR JSON (Mode B)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import save_json


def parse_previous_docx(docx_path: Path) -> dict[str, Any]:
    """Extract tables, columns, keys, indexes, metadata, and manual notes from a prior DOCX.

    Must emit explicit warnings if template structure was manually altered; never skip silently.
    TODO (Phase 4): Implement python-docx table/heading extraction.
    """
    raise NotImplementedError(f"Previous DOCX parser not yet implemented for {docx_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse previous TKCSDL .docx into IR JSON.")
    parser.add_argument("--docx", required=True, type=Path, help="Path to previous TKCSDL .docx")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = parse_previous_docx(args.docx)
    save_json(ir, args.output)


if __name__ == "__main__":
    main()
