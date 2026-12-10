"""Deterministic Design IR -> editable .drawio (mxGraph XML) ERD exporter.

Produces a companion .drawio file alongside the DOCX deliverable so users can
open, rearrange, and edit the ERD directly in draw.io / diagrams.net (or later
re-import it into the diagram-design skill via drawio_extract.py).

Note: PNG images embedded into the TKCSDL DOCX are still rendered exclusively by
the installed diagram-design skill (visual type db-schema). This script is only a
lossless IR-to-draw.io XML serializer for the editable companion deliverable.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import (  # noqa: E402
    extract_table_foreign_keys,
    extract_table_pk_columns,
    format_data_type,
    load_json,
    relationship_multiplicity,
    table_key,
)

_HEX_RE = re.compile(r"^#?[0-9A-Fa-f]{6}$")

_DEFAULT_PALETTE = {
    "header_fill": "#1F4E79",
    "header_text": "#FFFFFF",
    "table_fill": "#FFFFFF",
    "table_stroke": "#1F4E79",
    "row_text": "#1E293B",
    "pk_fill": "#EEF5FC",
    "edge_stroke": "#475569",
    "font_family": "Arial",
}


def _normalize_hex(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not _HEX_RE.match(s):
        return None
    return s if s.startswith("#") else f"#{s}"


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (_lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _extract_palette(inspection: dict[str, Any] | None) -> dict[str, str]:
    palette = dict(_DEFAULT_PALETTE)
    if not isinstance(inspection, dict):
        return palette

    vs = inspection.get("visual_style") or {}
    fills = [_normalize_hex(c) for c in (vs.get("table_fills") or vs.get("fills") or [])]
    colors = [_normalize_hex(c) for c in (vs.get("text_colors") or vs.get("colors") or [])]
    fonts = [str(f).strip() for f in (vs.get("fonts") or []) if str(f).strip()]

    # Pick a dark non-black/non-white accent fill from template if available.
    for cand in [*fills, *colors]:
        if not cand:
            continue
        lum = _relative_luminance(cand)
        if 0.03 <= lum <= 0.35:
            palette["header_fill"] = cand
            palette["table_stroke"] = cand
            palette["header_text"] = "#FFFFFF"
            break
    if fonts:
        palette["font_family"] = fonts[0]
    return palette


def _crow_arrow(multiplicity: str) -> str:
    """Map multiplicity string ('1', '0..1', '0..N', '1..N') to draw.io ER arrow style."""
    m = multiplicity.strip()
    if m == "1":
        return "ERmandOne"
    if m == "0..1":
        return "ERzeroToOne"
    if m in {"1..N", "1..*"}:
        return "ERoneToMany"
    return "ERzeroToMany"


def _format_edge_label(fk: dict[str, Any], mult: dict[str, str]) -> str:
    parts = [f"{mult['sources_per_referenced']} : {mult['referenced_per_source']}"]
    if fk.get("logical_only"):
        parts.append("Logic (No FK)")
    actions: list[str] = []
    if fk.get("on_delete"):
        actions.append(f"ON DELETE {fk['on_delete']}")
    if fk.get("on_update"):
        actions.append(f"ON UPDATE {fk['on_update']}")
    if actions:
        parts.append(" / ".join(actions))
    return "\n".join(parts)


def build_drawio_xml(
    ir: dict[str, Any],
    *,
    inspection: dict[str, Any] | None = None,
    diagram_name: str | None = None,
) -> str:
    """Serialize Design IR into a deterministic, editable draw.io (<mxfile>) XML string."""
    palette = _extract_palette(inspection)
    tables = list(ir.get("tables") or [])
    if not tables:
        raise ValueError("Design IR contains no tables to export.")

    system_name = str((ir.get("metadata") or {}).get("system_name") or "Database ERD").strip()
    page_title = diagram_name or f"{system_name} - ERD"

    # Stable ordering: group by module then canonical table key.
    ordered_tables = sorted(
        tables,
        key=lambda t: (str(t.get("module") or "").lower(), table_key(t).lower()),
    )

    # Compute deterministic box dimensions for each table.
    row_h = 26
    header_h = 32
    key_col_w = 54
    min_name_w = 130
    min_type_w = 110
    char_px = 7

    table_metrics: dict[str, dict[str, Any]] = {}
    for tbl in ordered_tables:
        tkey = table_key(tbl)
        cols = list(tbl.get("columns") or [])
        max_name_len = max((len(str(c.get("name") or "")) for c in cols), default=8)
        max_type_len = max((len(format_data_type(c)) for c in cols), default=8)
        name_w = max(min_name_w, min(260, max_name_len * char_px + 20))
        type_w = max(min_type_w, min(220, max_type_len * char_px + 20))
        width = max(key_col_w + name_w + type_w, len(tkey) * 8 + 36)
        height = header_h + max(1, len(cols)) * row_h
        table_metrics[tkey] = {
            "table": tbl,
            "width": width,
            "height": height,
            "key_w": key_col_w,
            "name_w": name_w,
            "type_w": width - key_col_w - name_w,
        }

    # Grid layout with generous spacing for clean orthogonal Crow's Foot routing.
    n_tables = len(ordered_tables)
    grid_cols = max(1, min(4, math.ceil(math.sqrt(n_tables))))
    h_gap = 120
    v_gap = 90
    margin_x = 60
    margin_y = 60

    col_widths = [0] * grid_cols
    row_count = math.ceil(n_tables / grid_cols)
    row_heights = [0] * row_count
    for idx, tbl in enumerate(ordered_tables):
        tkey = table_key(tbl)
        gc = idx % grid_cols
        gr = idx // grid_cols
        col_widths[gc] = max(col_widths[gc], table_metrics[tkey]["width"])
        row_heights[gr] = max(row_heights[gr], table_metrics[tkey]["height"])

    col_x = [margin_x]
    for gc in range(1, grid_cols):
        col_x.append(col_x[-1] + col_widths[gc - 1] + h_gap)
    row_y = [margin_y]
    for gr in range(1, row_count):
        row_y.append(row_y[-1] + row_heights[gr - 1] + v_gap)

    page_w = max(1200, col_x[-1] + col_widths[-1] + margin_x)
    page_h = max(850, row_y[-1] + row_heights[-1] + margin_y)

    mxfile = ET.Element(
        "mxfile",
        {
            "host": "database-design-skill",
            "agent": "database-design/export_drawio.py",
            "version": "24.7.0",
            "type": "device",
        },
    )
    diagram = ET.SubElement(mxfile, "diagram", {"id": "erd-overall", "name": page_title})
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": "1422",
            "dy": "794",
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(page_w),
            "pageHeight": str(page_h),
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})

    next_id = 2

    def alloc_id() -> str:
        nonlocal next_id
        val = str(next_id)
        next_id += 1
        return val

    font = palette["font_family"]
    table_cell_ids: dict[str, str] = {}
    column_row_ids: dict[tuple[str, str], str] = {}

    for idx, tbl in enumerate(ordered_tables):
        tkey = table_key(tbl)
        m = table_metrics[tkey]
        gc = idx % grid_cols
        gr = idx // grid_cols
        x = col_x[gc]
        y = row_y[gr]

        tbl_id = alloc_id()
        table_cell_ids[tkey] = tbl_id

        tbl_style = (
            f"shape=table;startSize={header_h};container=1;collapsible=1;"
            "childLayout=tableLayout;fixedRows=1;rowLines=0;fontStyle=1;"
            "align=center;resizeLast=1;html=1;"
            f"fillColor={palette['header_fill']};fontColor={palette['header_text']};"
            f"strokeColor={palette['table_stroke']};fontFamily={font};fontSize=12;"
        )
        tbl_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": tbl_id,
                "value": tkey,
                "style": tbl_style,
                "vertex": "1",
                "parent": "1",
            },
        )
        ET.SubElement(
            tbl_cell,
            "mxGeometry",
            {
                "x": str(x),
                "y": str(y),
                "width": str(m["width"]),
                "height": str(m["height"]),
                "as": "geometry",
            },
        )

        pk_cols = set(extract_table_pk_columns(tbl))
        fk_cols = {c for fk in extract_table_foreign_keys(tbl) for c in fk["columns"]}

        for r_idx, col in enumerate(tbl.get("columns") or []):
            col_name = str(col["name"])
            is_pk = col_name in pk_cols or bool(col.get("is_pk"))
            is_fk = col_name in fk_cols or bool(col.get("is_fk"))
            badges: list[str] = []
            if is_pk:
                badges.append("PK")
            if is_fk:
                badges.append("FK")
            badge_text = ",".join(badges)
            type_text = format_data_type(col)

            row_id = alloc_id()
            column_row_ids[(tkey, col_name)] = row_id
            row_fill = palette["pk_fill"] if is_pk else palette["table_fill"]
            row_style = (
                "shape=tableRow;horizontal=0;startSize=0;swimlaneHead=0;swimlaneBody=0;"
                "top=0;left=0;bottom=0;right=0;dropTarget=0;collapsible=0;recursiveResize=0;"
                "expand=0;fontStyle=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;"
                f"fillColor={row_fill};strokeColor=inherit;"
            )
            row_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": row_id,
                    "value": "",
                    "style": row_style,
                    "vertex": "1",
                    "parent": tbl_id,
                },
            )
            ET.SubElement(
                row_cell,
                "mxGeometry",
                {
                    "y": str(header_h + r_idx * row_h),
                    "width": str(m["width"]),
                    "height": str(row_h),
                    "as": "geometry",
                },
            )

            # Cell 1: PK/FK badge
            c1 = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": alloc_id(),
                    "value": badge_text,
                    "style": (
                        "shape=partialRectangle;connectable=0;fillColor=none;top=0;left=0;"
                        "bottom=0;right=0;fontStyle=1;overflow=hidden;whiteSpace=wrap;html=1;"
                        f"fontFamily={font};fontSize=10;fontColor={palette['header_fill']};"
                    ),
                    "vertex": "1",
                    "parent": row_id,
                },
            )
            ET.SubElement(
                c1,
                "mxGeometry",
                {"width": str(m["key_w"]), "height": str(row_h), "as": "geometry"},
            )

            # Cell 2: column name
            name_style_flag = "1" if is_pk else "0"
            c2 = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": alloc_id(),
                    "value": col_name,
                    "style": (
                        "shape=partialRectangle;connectable=0;fillColor=none;top=0;left=0;"
                        f"bottom=0;right=0;align=left;spacingLeft=6;fontStyle={name_style_flag};"
                        f"overflow=hidden;whiteSpace=wrap;html=1;fontFamily={font};fontSize=11;"
                        f"fontColor={palette['row_text']};"
                    ),
                    "vertex": "1",
                    "parent": row_id,
                },
            )
            ET.SubElement(
                c2,
                "mxGeometry",
                {
                    "x": str(m["key_w"]),
                    "width": str(m["name_w"]),
                    "height": str(row_h),
                    "as": "geometry",
                },
            )

            # Cell 3: exact data type (bare VARCHAR when unbounded)
            c3 = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": alloc_id(),
                    "value": type_text,
                    "style": (
                        "shape=partialRectangle;connectable=0;fillColor=none;top=0;left=0;"
                        "bottom=0;right=0;align=right;spacingRight=6;overflow=hidden;"
                        f"whiteSpace=wrap;html=1;fontFamily={font};fontSize=10;"
                        "fontColor=#475569;"
                    ),
                    "vertex": "1",
                    "parent": row_id,
                },
            )
            ET.SubElement(
                c3,
                "mxGeometry",
                {
                    "x": str(m["key_w"] + m["name_w"]),
                    "width": str(m["type_w"]),
                    "height": str(row_h),
                    "as": "geometry",
                },
            )

    # Emit Crow's Foot edges for every declared FK (preserving composite/multiple FKs).
    for tbl in ordered_tables:
        tkey = table_key(tbl)
        for fk in extract_table_foreign_keys(tbl):
            ref_tkey = fk["ref_table"]
            if ref_tkey not in table_cell_ids:
                continue
            src_col = fk["columns"][0]
            tgt_col = fk["ref_columns"][0]
            src_id = column_row_ids.get((tkey, src_col)) or table_cell_ids[tkey]
            tgt_id = column_row_ids.get((ref_tkey, tgt_col)) or table_cell_ids[ref_tkey]
            mult = relationship_multiplicity(tbl, fk)
            start_arrow = _crow_arrow(mult["sources_per_referenced"])
            end_arrow = _crow_arrow(mult["referenced_per_source"])
            label = _format_edge_label(fk, mult)

            dash_style = "dashed=1;dashPattern=6 4;" if fk.get("logical_only") else ""
            edge_style = (
                "edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;"
                f"html=1;{dash_style}strokeColor={palette['edge_stroke']};strokeWidth=1.5;"
                f"startArrow={start_arrow};startFill=0;endArrow={end_arrow};endFill=0;"
                f"fontFamily={font};fontSize=10;fontColor={palette['row_text']};"
                "labelBackgroundColor=#FFFFFF;"
            )
            edge_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": alloc_id(),
                    "value": label,
                    "style": edge_style,
                    "edge": "1",
                    "parent": "1",
                    "source": src_id,
                    "target": tgt_id,
                },
            )
            ET.SubElement(edge_cell, "mxGeometry", {"relative": "1", "as": "geometry"})

    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        mxfile, encoding="unicode"
    )


def export_drawio_file(
    ir: dict[str, Any],
    output_path: Path,
    *,
    inspection: dict[str, Any] | None = None,
    diagram_name: str | None = None,
) -> dict[str, Any]:
    """Write the companion editable .drawio file atomically and return summary metadata."""
    xml_text = build_drawio_xml(ir, inspection=inspection, diagram_name=diagram_name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_text(xml_text, encoding="utf-8")
    tmp_path.replace(output_path)

    fk_count = sum(len(extract_table_foreign_keys(t)) for t in ir.get("tables") or [])
    return {
        "output_path": str(output_path),
        "table_count": len(ir.get("tables") or []),
        "fk_edge_count": fk_count,
        "byte_size": output_path.stat().st_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export a companion editable .drawio ERD from TKCSDL Design IR."
    )
    parser.add_argument("--ir", required=True, type=Path, help="Input Design IR JSON path")
    parser.add_argument("--output", required=True, type=Path, help="Output .drawio file path")
    parser.add_argument(
        "--inspection",
        type=Path,
        default=None,
        help="Optional template_structure.json for deriving header/accent palette",
    )
    parser.add_argument("--name", default=None, help="Optional diagram tab name")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON summary")
    args = parser.parse_args()

    try:
        ir = load_json(args.ir)
        inspection = load_json(args.inspection) if args.inspection else None
        summary = export_drawio_file(
            ir,
            args.output,
            inspection=inspection,
            diagram_name=args.name,
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)

    if args.as_json:
        print(json.dumps({"ok": True, **summary}, ensure_ascii=False, indent=2))
    else:
        print(
            f"Exported editable .drawio ERD: {summary['output_path']} "
            f"({summary['table_count']} tables, {summary['fk_edge_count']} FK edges)"
        )


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
