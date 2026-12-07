"""Parse UI mockup specs and reconcile screen fields with IR columns."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def reconcile_mockups(ir: dict[str, Any], mockup_path: Path) -> dict[str, Any]:
    """Map mockup screen fields to IR columns and record unmapped discrepancies.

    Any inferred mapping or column MUST be flagged `needs_confirmation=True`.
    TODO (Phase 5): Implement mockup extraction and cross-check logic.
    """
    raise NotImplementedError(f"Mockup reconciliation not yet implemented for {mockup_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile UI mockups against IR JSON.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--mockup", required=True, type=Path, help="Path to mockup file or directory")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    updated = reconcile_mockups(ir, args.mockup)
    save_json(updated, args.output)


if __name__ == "__main__":
    main()
