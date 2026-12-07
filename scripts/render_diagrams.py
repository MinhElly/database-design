"""Render ERD diagrams via diagram-design with content-hash caching and self_check."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.ir_utils import load_json, save_json


def render_diagrams(
    ir: dict[str, Any],
    out_dir: Path,
    brand_profile: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Invoke diagram-design (self_check.py + export_png.py/export_svg.py) for stale ERDs.

    Skips diagrams whose `content_hash` already matches a cached render unless `force=True`.
    TODO (Phase 3): Implement diagram-design invocation and cache lookup.
    """
    raise NotImplementedError(
        f"Diagram rendering not yet implemented (out_dir={out_dir}, profile={brand_profile}, force={force})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Render ERD diagrams from IR JSON.")
    parser.add_argument("--ir", required=True, type=Path, help="Input IR JSON path")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory for PNG/SVG/HTML")
    parser.add_argument("--brand-profile", type=Path, default=None, help="Brand profile JSON path")
    parser.add_argument("--force", action="store_true", help="Ignore content-hash cache and re-render all")
    parser.add_argument("--output", required=True, type=Path, help="Output IR JSON path")
    args = parser.parse_args()

    ir = load_json(args.ir)
    updated = render_diagrams(ir, out_dir=args.out_dir, brand_profile=args.brand_profile, force=args.force)
    save_json(updated, args.output)


if __name__ == "__main__":
    main()
