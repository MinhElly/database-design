"""Parse the 'Input CSDL' spreadsheet (.xlsx / .csv) into IR JSON."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import save_json


def parse_input_sheet(input_path: Path, sheet_name: str = "Input CSDL", dbms: str = "postgresql") -> dict[str, Any]:
    """Convert an Input CSDL sheet into an IR dictionary.

    TODO (Phase 1): Implement openpyxl / csv parsing according to references/input-schema.md.
    """
    raise NotImplementedError(f"Input parser not yet implemented for {input_path} (sheet={sheet_name}, dbms={dbms})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse Input CSDL spreadsheet into IR JSON.")
    parser.add_argument("--input", required=True, type=Path, help="Path to Input CSDL .xlsx or .csv")
    parser.add_argument("--sheet", default="Input CSDL", help="Worksheet name for .xlsx files")
    parser.add_argument("--dbms", default="postgresql", choices=["postgresql", "mysql", "sqlserver", "oracle", "generic"])
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = parse_input_sheet(args.input, sheet_name=args.sheet, dbms=args.dbms)
    save_json(ir, args.output)


if __name__ == "__main__":
    main()
