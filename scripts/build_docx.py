"""Populate TKCSDL_template.docx from IR JSON and rendered ERD images."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import REPO_ROOT, load_json

DEFAULT_TEMPLATE = REPO_ROOT / "assets" / "TKCSDL_template.docx"


def build_docx(ir: dict[str, Any], template_path: Path, output_path: Path) -> Path:
    """Clone bookmark blocks (TPL_ERD_BLOCK, TPL_TABLE_BLOCK, TPL_CODE_BLOCK) and fill placeholders.

    TODO (Phase 1): Implement python-docx template filling per references/doc-structure.md.
    """
    raise NotImplementedError(f"DOCX builder not yet implemented (template={template_path}, out={output_path})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build TKCSDL .docx from IR JSON and template.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="Template .docx path")
    parser.add_argument("--output", required=True, type=Path, help="Output .docx path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    build_docx(ir, template_path=args.template, output_path=args.output)


if __name__ == "__main__":
    main()
