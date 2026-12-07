"""Validate 1NF, 2NF, and 3NF rules against IR JSON and emit findings."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def validate_3nf(ir: dict[str, Any]) -> dict[str, Any]:
    """Run R3NF-01..R3NF-06 checks and append suggested fixes (`auto_suggested=True`).

    Respects `denormalization_exception.approved=True` on tables.
    TODO (Phase 2): Implement rules defined in references/rules-3nf.md.
    """
    raise NotImplementedError("3NF validator not yet implemented")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate 3NF normalization on IR JSON.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    validated = validate_3nf(ir)
    save_json(validated, args.output)


if __name__ == "__main__":
    main()
