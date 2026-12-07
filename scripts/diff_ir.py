"""Compare previous and new IR JSONs, merge manual notes, and emit changelog."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def diff_and_merge_ir(prev_ir: dict[str, Any], new_ir: dict[str, Any]) -> dict[str, Any]:
    """Classify added/modified/removed/renamed items, preserve notes, and flag breaking changes.

    TODO (Phase 4): Implement Mode B diff/merge per references/update-mode.md.
    """
    raise NotImplementedError("IR diff/merge not yet implemented")


def main() -> None:
    parser = argparse.ArgumentParser(description="Diff and merge previous and new IR JSON.")
    parser.add_argument("--prev", required=True, type=Path, help="Previous IR JSON path")
    parser.add_argument("--new", required=True, type=Path, help="New IR JSON path")
    parser.add_argument("--output", required=True, type=Path, help="Merged IR JSON path")
    args = parser.parse_args()

    prev_ir = load_json(args.prev)
    new_ir = load_json(args.new)
    merged = diff_and_merge_ir(prev_ir, new_ir)
    save_json(merged, args.output)


if __name__ == "__main__":
    main()
