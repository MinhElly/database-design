"""Validate data types, indexing, partitioning, and naming conventions."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def validate_performance(ir: dict[str, Any]) -> dict[str, Any]:
    """Run RPERF-* and RNAME-* checks and propose indexes/partitions (`auto_suggested=True`).

    TODO (Phase 2): Implement rules defined in references/rules-performance.md.
    """
    raise NotImplementedError("Performance validator not yet implemented")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate performance & naming rules on IR JSON.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    validated = validate_performance(ir)
    save_json(validated, args.output)


if __name__ == "__main__":
    main()
