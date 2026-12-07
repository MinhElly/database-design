"""Partition tables into modules (8-15 tables/diagram) and emit ERD specs."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def partition_erds(ir: dict[str, Any], specs_dir: Path, max_tables_per_diagram: int = 15) -> dict[str, Any]:
    """Build Level 1 overview and Level 2 module ERD specs with content hashes.

    TODO (Phase 3): Implement module clustering and stub-table resolution per references/rules-erd-partition.md.
    """
    raise NotImplementedError(
        f"ERD partitioning not yet implemented (specs_dir={specs_dir}, max={max_tables_per_diagram})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Partition IR tables into ERD specs.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--specs-dir", required=True, type=Path, help="Directory to write diagram spec files")
    parser.add_argument("--max-tables", type=int, default=15, help="Max tables per Level 2 ERD")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    updated = partition_erds(ir, specs_dir=args.specs_dir, max_tables_per_diagram=args.max_tables)
    save_json(updated, args.output)


if __name__ == "__main__":
    main()
