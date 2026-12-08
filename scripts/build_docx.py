"""Deterministic internal DOCX template inspection, copy-based population, and Document QA.

Maintains strict AI-first responsibility boundaries:
- AI Agent inspects the JSON produced by `inspect`, maps Design IR fields to the
  actual runtime template elements, and passes an explicit `document_mapping.json`.
- This module performs deterministic template inspection, copy-only population,
  repeating-block cloning, formatting preservation (where supported), and
  lightweight Document QA without hardcoding template-specific names or wording.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml import etree

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import (  # noqa: E402
    compute_content_hash,
    compute_file_sha256,
    extract_table_foreign_keys,
    extract_table_pk_columns,
    format_data_type,
    is_safe_workspace_path,
    load_json,
    resolve_workspace_path,
    save_json,
    table_key,
)
from scripts.qa_check import QAIssue, evaluate_erd_artifacts, evaluate_qa  # noqa: E402

TEMPLATE_INSPECTION_VERSION = "1.0.0"
MAPPING_VERSION = "1.0.0"

_TOKEN_RE = re.compile(r"(\{\{[^}]+\}\}|\[[^\]]{2,40}\])")
_CELL_REF_RE = re.compile(r"^tbl:(\d+):r(\d+):c(\d+)$")
_PARA_REF_RE = re.compile(r"^p:(\d+)$")
_TBL_REF_RE = re.compile(r"^tbl:(\d+)$")


class DocxBuildError(Exception):
    """Raised when template inspection, mapping validation, or DOCX generation fails."""


@dataclass
class DocxQAReport:
    """Structured result of deterministic Document QA checks (separate from IR QA)."""

    document_status: Literal["draft", "ready_for_review"]
    passed: bool
    template_sha256_before: str
    template_sha256_after: str
    applied_operations: int = 0
    repeated_block_counts: dict[str, int] = field(default_factory=dict)
    embedded_erd_blocks: list[dict[str, Any]] = field(default_factory=list)
    unresolved_mappings: list[dict[str, Any]] = field(default_factory=list)
    errors: list[QAIssue] = field(default_factory=list)
    warnings: list[QAIssue] = field(default_factory=list)
    checked_artifacts: list[str] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)

    def add_error(self, code: str, target: str, message: str) -> None:
        self.errors.append(QAIssue(code=code, severity="error", target=target, message=message))
        self.passed = False

    def add_warning(self, code: str, target: str, message: str) -> None:
        self.warnings.append(QAIssue(code=code, severity="warning", target=target, message=message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_status": self.document_status,
            "passed": self.passed,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "template_sha256_before": self.template_sha256_before,
            "template_sha256_after": self.template_sha256_after,
            "applied_operations": self.applied_operations,
            "repeated_block_counts": self.repeated_block_counts,
            "embedded_erd_blocks": self.embedded_erd_blocks,
            "unresolved_mappings": self.unresolved_mappings,
            "checked_artifacts": self.checked_artifacts,
            "not_checked": self.not_checked,
            "errors": [asdict(item) for item in self.errors],
            "warnings": [asdict(item) for item in self.warnings],
        }


# `compute_file_sha256` is imported from `scripts.ir_utils` and re-exported here.


def _validate_docx_path(path: Path, *, label: str = "Template") -> Path:
    if not path.exists():
        raise DocxBuildError(f"{label} file not found: {path}")
    if not path.is_file():
        raise DocxBuildError(f"{label} path is not a file: {path}")
    if path.suffix.lower() != ".docx":
        raise DocxBuildError(
            f"Unsupported {label.lower()} format '{path.suffix or '<none>'}' for '{path.name}'. "
            "Expected a .docx file."
        )
    if not zipfile.is_zipfile(path):
        raise DocxBuildError(f"{label} '{path.name}' is not a valid DOCX/ZIP archive.")
    return path


def _open_docx(path: Path, *, label: str = "Template") -> Document:
    _validate_docx_path(path, label=label)
    try:
        return Document(str(path))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise DocxBuildError(f"Failed to open {label.lower()} '{path.name}': {exc}") from exc


def _enum_name(value: Any) -> str:
    name = getattr(value, "name", None)
    return str(name) if name else str(value)


def _length_to_mm(length: Any) -> float | None:
    if length is None:
        return None
    try:
        return round(float(length.mm), 1)
    except (AttributeError, TypeError, ValueError):
        return None


def _table_column_widths_mm(table: Table) -> list[float | None]:
    widths: list[float | None] = []
    tbl_grid = table._tbl.find(qn("w:tblGrid"))
    if tbl_grid is not None:
        for grid_col in tbl_grid.findall(qn("w:gridCol")):
            w_val = grid_col.get(qn("w:w"))
            if w_val and w_val.isdigit():
                # 1 twip = 1/1440 inch = 25.4/1440 mm
                widths.append(round(int(w_val) * 25.4 / 1440.0, 1))
            else:
                widths.append(None)
        return widths
    for col in table.columns:
        widths.append(_length_to_mm(col.width))
    return widths


def _inspect_table(table: Table, *, table_index: int, body_index: int) -> dict[str, Any]:
    rows_info: list[dict[str, Any]] = []
    merged_cells: list[dict[str, Any]] = []
    repeating_header_rows: list[int] = []

    for r_idx, row in enumerate(table.rows):
        tr_pr = row._tr.find(qn("w:trPr"))
        is_header = tr_pr is not None and tr_pr.find(qn("w:tblHeader")) is not None
        if is_header:
            repeating_header_rows.append(r_idx)

        seen_tcs: set[int] = set()
        cells_info: list[dict[str, Any]] = []
        for c_idx, cell in enumerate(row.cells):
            tc_id = id(cell._tc)
            is_dup = tc_id in seen_tcs
            seen_tcs.add(tc_id)

            tc_pr = cell._tc.find(qn("w:tcPr"))
            grid_span = 1
            v_merge: str | None = None
            if tc_pr is not None:
                gs = tc_pr.find(qn("w:gridSpan"))
                if gs is not None and (gs.get(qn("w:val")) or "").isdigit():
                    grid_span = int(gs.get(qn("w:val")))
                vm = tc_pr.find(qn("w:vMerge"))
                if vm is not None:
                    v_merge = vm.get(qn("w:val")) or "continue"

            if not is_dup and (grid_span > 1 or v_merge is not None):
                merged_cells.append(
                    {
                        "row": r_idx,
                        "col": c_idx,
                        "grid_span": grid_span,
                        "v_merge": v_merge,
                    }
                )

            text = cell.text
            cell_entry: dict[str, Any] = {
                "col_index": c_idx,
                "text": text,
                "detected_tokens": _TOKEN_RE.findall(text),
            }
            if is_dup:
                cell_entry["merged_continuation"] = True
            if grid_span > 1:
                cell_entry["grid_span"] = grid_span
            if v_merge is not None:
                cell_entry["v_merge"] = v_merge
            cells_info.append(cell_entry)

        rows_info.append(
            {
                "row_index": r_idx,
                "is_header": is_header,
                "cells": cells_info,
            }
        )

    return {
        "ref": f"tbl:{table_index}",
        "kind": "table",
        "body_index": body_index,
        "table_index": table_index,
        "style": table.style.name if table.style else None,
        "row_count": len(table.rows),
        "col_count": len(table.columns),
        "column_widths_mm": _table_column_widths_mm(table),
        "has_merged_cells": len(merged_cells) > 0,
        "merged_cells": merged_cells,
        "repeating_header_rows": repeating_header_rows,
        "rows": rows_info,
    }


def inspect_template(template_path: str | Path) -> dict[str, Any]:
    """Deterministically inspect a runtime internal DOCX template structure."""
    path = _validate_docx_path(Path(template_path), label="Template")
    doc = _open_docx(path, label="Template")
    content_sha256 = compute_file_sha256(path)

    sections_out: list[dict[str, Any]] = []
    for idx, sec in enumerate(doc.sections):
        sec_info: dict[str, Any] = {
            "index": idx,
            "start_type": _enum_name(sec.start_type),
            "orientation": _enum_name(sec.orientation),
            "page_width_mm": _length_to_mm(sec.page_width),
            "page_height_mm": _length_to_mm(sec.page_height),
            "margins_mm": {
                "top": _length_to_mm(sec.top_margin),
                "bottom": _length_to_mm(sec.bottom_margin),
                "left": _length_to_mm(sec.left_margin),
                "right": _length_to_mm(sec.right_margin),
            },
            "different_first_page": bool(sec.different_first_page_header_footer),
            "header_paragraph_count": len(sec.header.paragraphs),
            "header_table_count": len(sec.header.tables),
            "footer_paragraph_count": len(sec.footer.paragraphs),
            "footer_table_count": len(sec.footer.tables),
        }
        if sec.different_first_page_header_footer:
            sec_info["first_page_header_paragraph_count"] = len(sec.first_page_header.paragraphs)
            sec_info["first_page_footer_paragraph_count"] = len(sec.first_page_footer.paragraphs)
        sections_out.append(sec_info)

    body = doc.element.body
    elements_out: list[dict[str, Any]] = []
    content_controls: list[dict[str, Any]] = []
    styles_used: set[str] = set()
    fields: list[str] = []

    for instr in body.iter(qn("w:instrText")):
        text = (instr.text or "").strip()
        if text:
            fields.append(text)
    for fld in body.iter(qn("w:fldSimple")):
        instr_val = (fld.get(qn("w:instr")) or "").strip()
        if instr_val:
            fields.append(instr_val)

    drawings_count = sum(1 for _ in body.iter(qn("w:drawing")))
    tracked_change_count = sum(1 for _ in body.iter(qn("w:ins"))) + sum(
        1 for _ in body.iter(qn("w:del"))
    )
    comment_ref_count = sum(1 for _ in body.iter(qn("w:commentReference")))
    ole_object_count = sum(1 for _ in body.iter(qn("w:object")))
    unsupported_features: list[str] = []
    if tracked_change_count > 0:
        unsupported_features.append(f"tracked_changes ({tracked_change_count})")
    if comment_ref_count > 0:
        unsupported_features.append(f"word_comments ({comment_ref_count})")
    if ole_object_count > 0:
        unsupported_features.append(f"embedded_ole_objects ({ole_object_count})")

    # Track top-level bookmark spans by body child index.
    open_bookmarks: dict[str, dict[str, Any]] = {}
    bookmarks_out: list[dict[str, Any]] = []
    body_index_to_ref: dict[int, str] = {}

    p_idx = 0
    t_idx = 0
    for body_idx, child in enumerate(body):
        tag = child.tag.split("}")[-1]
        if tag == "p":
            para = doc.paragraphs[p_idx]
            style_name = para.style.name if para.style else None
            if style_name:
                styles_used.add(style_name)
            text = "".join(
                (n.text or "")
                if n.tag == qn("w:t")
                else "\t"
                if n.tag == qn("w:tab")
                else "\n"
                if n.get(qn("w:type")) != "page"
                else ""
                for n in child.iter()
                if n.tag in {qn("w:t"), qn("w:tab"), qn("w:br")}
            )
            ref = f"p:{p_idx}"
            body_index_to_ref[body_idx] = ref
            elements_out.append(
                {
                    "ref": ref,
                    "kind": "paragraph",
                    "body_index": body_idx,
                    "paragraph_index": p_idx,
                    "style": style_name,
                    "text": text,
                    "run_count": len(para.runs),
                    "has_page_break": any(
                        br.get(qn("w:type")) == "page" for br in child.iter(qn("w:br"))
                    ),
                    "has_drawing": child.find(f".//{qn('w:drawing')}") is not None,
                    "has_tabs": child.find(f".//{qn('w:tab')}") is not None,
                    "detected_tokens": _TOKEN_RE.findall(text),
                }
            )
            p_idx += 1
        elif tag == "tbl":
            tbl = doc.tables[t_idx]
            if tbl.style and tbl.style.name:
                styles_used.add(tbl.style.name)
            ref = f"tbl:{t_idx}"
            body_index_to_ref[body_idx] = ref
            elements_out.append(_inspect_table(tbl, table_index=t_idx, body_index=body_idx))
            t_idx += 1
        elif tag == "sdt":
            tag_el = child.find(f".//{qn('w:tag')}")
            alias_el = child.find(f".//{qn('w:alias')}")
            sdt_instrs = [
                (el.text or "").strip() for el in child.iter(qn("w:instrText")) if el.text
            ]
            content_controls.append(
                {
                    "body_index": body_idx,
                    "tag": tag_el.get(qn("w:val")) if tag_el is not None else None,
                    "alias": alias_el.get(qn("w:val")) if alias_el is not None else None,
                    "contains_toc": any(i.upper().startswith("TOC") for i in sdt_instrs),
                }
            )
        elif tag == "bookmarkStart":
            bm_id = child.get(qn("w:id")) or str(body_idx)
            bm_name = child.get(qn("w:name")) or f"bookmark_{bm_id}"
            open_bookmarks[bm_id] = {
                "name": bm_name,
                "start_marker_index": body_idx,
            }
        elif tag == "bookmarkEnd":
            bm_id = child.get(qn("w:id"))
            if bm_id and bm_id in open_bookmarks:
                bm = open_bookmarks.pop(bm_id)
                start_idx = bm["start_marker_index"] + 1
                end_idx = body_idx - 1
                span_refs = [
                    body_index_to_ref[i]
                    for i in range(start_idx, end_idx + 1)
                    if i in body_index_to_ref
                ]
                bookmarks_out.append(
                    {
                        "name": bm["name"],
                        "start_body_index": start_idx,
                        "end_body_index": end_idx,
                        "element_refs": span_refs,
                    }
                )

    # Normal Word bookmarks are descendants of paragraphs, not body siblings.
    bookmark_starts = {}
    existing_names = {b["name"] for b in bookmarks_out}
    for body_idx, child in enumerate(body):
        for node in child.iter():
            if node.tag == qn("w:bookmarkStart"):
                bookmark_starts[node.get(qn("w:id"))] = (node.get(qn("w:name")), body_idx)
            elif node.tag == qn("w:bookmarkEnd"):
                start = bookmark_starts.pop(node.get(qn("w:id")), None)
                if start and start[0] not in existing_names:
                    bookmarks_out.append(
                        {
                            "name": start[0],
                            "start_body_index": start[1],
                            "end_body_index": body_idx,
                            "element_refs": [
                                body_index_to_ref[i]
                                for i in range(start[1], body_idx + 1)
                                if i in body_index_to_ref
                            ],
                        }
                    )

    stories = []
    for index, section in enumerate(doc.sections):
        for kind in ("header", "footer"):
            for variant, prefix in (
                ("default", ""),
                ("first", "first_page_"),
                ("even", "even_page_"),
            ):
                story = getattr(section, prefix + kind)
                ref = f"{kind}:{index}:{variant}:"
                stories.append(
                    {
                        "ref": ref,
                        "linked_to_previous": story.is_linked_to_previous,
                        "paragraphs": [
                            {"ref": ref + f"p:{i}", "text": p.text}
                            for i, p in enumerate(story.paragraphs)
                        ],
                        "tables": [
                            _inspect_table(t, table_index=i, body_index=-1)
                            | {"ref": ref + f"tbl:{i}"}
                            for i, t in enumerate(story.tables)
                        ],
                    }
                )

    return {
        "template_inspection_version": TEMPLATE_INSPECTION_VERSION,
        "source": {
            "file": path.name,
            "content_sha256": content_sha256,
            "file_size_bytes": path.stat().st_size,
        },
        "summary": {
            "section_count": len(sections_out),
            "paragraph_count": p_idx,
            "table_count": t_idx,
            "bookmark_count": len(bookmarks_out),
            "sdt_count": len(content_controls),
            "field_count": len(fields),
            "drawing_count": drawings_count,
            "tracked_change_count": tracked_change_count,
            "comment_reference_count": comment_ref_count,
            "ole_object_count": ole_object_count,
        },
        "unsupported_features": unsupported_features,
        "sections": sections_out,
        "stories": stories,
        "styles_used": sorted(styles_used),
        "visual_style": _inspect_visual_style(doc),
        "bookmarks": bookmarks_out,
        "fields": fields,
        "content_controls": content_controls,
        "elements": elements_out,
    }


def _inspect_visual_style(doc: Any) -> dict[str, Any]:
    """Inventory template tokens for the agent's template-derived diagram skin.

    Explicit colors are evidence, not a guessed brand. Theme/image colors need
    visual/theme inspection; absent colors never imply the diagram default skin.
    """
    colors: Counter[str] = Counter()
    fills: Counter[str] = Counter()
    fonts: Counter[str] = Counter()
    theme_colors = {}
    from lxml import etree

    for part in doc.part.related_parts.values():
        if part.content_type.endswith("theme+xml"):
            theme = etree.fromstring(part.blob)
            for scheme in theme.iter(qn("a:clrScheme")):
                for role in scheme:
                    color = next(iter(role), None)
                    if color is not None:
                        value = color.get("lastClr") or color.get("val", "")
                        if re.fullmatch(r"[0-9a-fA-F]{6}", value):
                            theme_colors[role.tag.split("}")[-1]] = "#" + value.upper()
    for root in (doc.element, doc.styles.element):
        for node in root.iter():
            if node.tag == qn("w:color"):
                value = node.get(qn("w:val"), "")
                if re.fullmatch(r"[0-9a-fA-F]{6}", value):
                    colors["#" + value.upper()] += 1
            elif node.tag == qn("w:shd"):
                value = node.get(qn("w:fill"), "")
                if re.fullmatch(r"[0-9a-fA-F]{6}", value):
                    fills["#" + value.upper()] += 1
            elif node.tag == qn("w:rFonts"):
                value = node.get(qn("w:ascii")) or node.get(qn("w:hAnsi"))
                if value:
                    fonts[value] += 1
    return {
        "text_colors": dict(colors.most_common()),
        "fills": dict(fills.most_common()),
        "theme_colors": theme_colors,
        "fonts": dict(fonts.most_common()),
        "palette_source": "template",
        "notes": "Resolve theme/image colors and choose contrasting roles from this template.",
    }


# ---------------------------------------------------------------------------
# IR Value Resolution (Pure Projections — No Database Reasoning)
# ---------------------------------------------------------------------------


_table_pk_columns = extract_table_pk_columns


def _table_fk_columns(table: dict[str, Any]) -> set[str]:
    fk_cols = {c["name"] for c in table.get("columns", []) if c.get("is_fk")}
    for fk in (table.get("constraints") or {}).get("foreign_keys") or []:
        fk_cols.update(fk.get("columns") or [])
    return fk_cols


def _format_pk_summary(table: dict[str, Any]) -> str:
    cols_list = _table_pk_columns(table)
    return ", ".join(cols_list) or "chưa cấp"


def _format_fk_summary(table: dict[str, Any]) -> str:
    return "; ".join(
        dict.fromkeys(
            f"{src} -> {fk['ref_table']}.{ref}"
            for fk in extract_table_foreign_keys(table)
            for src, ref in zip(fk["columns"], fk["ref_columns"], strict=True)
        )
    )


def _format_unique_summary(table: dict[str, Any]) -> str:
    parts: list[str] = []
    pk = set(_table_pk_columns(table))
    for uc in (table.get("constraints") or {}).get("unique_constraints") or []:
        # A PK already enforces uniqueness; do not add redundant UNIQUE(id).
        if pk and set(uc.get("columns") or []) == pk:
            continue
        cols = ", ".join(uc.get("columns") or [])
        parts.append(f"Duy nhất: {cols}")
    return "; ".join(parts)


def _format_check_summary(table: dict[str, Any]) -> str:
    parts: list[str] = []
    for chk in (table.get("constraints") or {}).get("check_constraints") or []:
        if chk.get("description"):
            parts.append(str(chk["description"]))
    return "; ".join(parts)


def _format_partition_summary(table: dict[str, Any]) -> str:
    part = table.get("partition")
    if not isinstance(part, dict):
        return ""
    bits: list[str] = []
    if part.get("strategy"):
        bits.append(f"Chiến lược: {part['strategy']}")
    if part.get("key_columns"):
        bits.append(f"Cột phân vùng: {', '.join(part['key_columns'])}")
    if part.get("granularity"):
        bits.append(f"Chu kỳ: {part['granularity']}")
    if part.get("retention"):
        bits.append(f"Lưu trữ: {part['retention']}")
    if part.get("reason"):
        bits.append(f"Lý do: {part['reason']}")
    return "; ".join(bits)


def _format_fd_summary(table: dict[str, Any]) -> str:
    parts: list[str] = []
    for fd in table.get("functional_dependencies") or []:
        det = ", ".join(fd.get("determinant") or [])
        dep = ", ".join(fd.get("dependent") or [])
        status = fd.get("status")
        suffix = f" [{status}]" if status else ""
        parts.append(f"({det}) -> ({dep}){suffix}")
    return "; ".join(parts)


def _format_denorm_summary(table: dict[str, Any]) -> str:
    parts: list[str] = []
    tbl_ex = table.get("denormalization_exception")
    if isinstance(tbl_ex, dict) and tbl_ex.get("reason"):
        parts.append(f"Table: {tbl_ex['reason']}")
    for col in table.get("columns", []):
        col_ex = col.get("denormalization_exception")
        if isinstance(col_ex, dict) and col_ex.get("reason"):
            parts.append(f"{col['name']}: {col_ex['reason']}")
    return "; ".join(parts)


def _format_triggers_summary(table: dict[str, Any]) -> str:
    parts: list[str] = []
    for trig in table.get("triggers") or []:
        if trig.get("status") != "confirmed" or trig.get("needs_confirmation"):
            continue
        name = trig.get("name") or "Trigger"
        fallback = f"{trig.get('timing', '')} {trig.get('event', '')}".strip()
        desc = trig.get("description") or fallback
        if desc:
            parts.append(f"{name}: {desc}")
    return "; ".join(parts) or "N/A"


def _resolve_derived(
    expr: str,
    item: Any,
    *,
    parent_item: Any = None,
    index0: int = 0,
) -> Any:
    if expr == "$index1":
        return str(index0 + 1)
    if expr == "$table_key" and isinstance(item, dict) and "name" in item:
        return table_key(item)

    if not expr.startswith("$derived."):
        return None

    key = expr[len("$derived.") :]
    if not isinstance(item, dict):
        return None

    if key == "nullable_flag":
        return "N" if item.get("input_required") is True else ""
    if key == "unique_flag":
        val = item.get("unique")
        # A single-column UNIQUE constraint is also authoritative. Composite
        # membership must never be rendered as per-column uniqueness.
        if isinstance(parent_item, dict):
            for uc in (parent_item.get("constraints") or {}).get("unique_constraints") or []:
                if uc.get("columns") == [item.get("name")]:
                    val = True
        return "X" if val is True else ""
    if key == "data_type_with_length":
        return format_data_type(item)
    if key == "key_flag":
        is_pk = bool(item.get("is_pk"))
        is_fk = bool(item.get("is_fk"))
        if isinstance(parent_item, dict) and "columns" in parent_item:
            is_pk = is_pk or item.get("name") in _table_pk_columns(parent_item)
            is_fk = is_fk or item.get("name") in _table_fk_columns(parent_item)
        flags: list[str] = []
        if is_pk:
            flags.append("PK")
        if is_fk:
            flags.append("FK")
        return ", ".join(flags)
    if key == "column_description_with_notes":
        desc = item.get("description") or ""
        notes: list[str] = []
        if item.get("manual_notes"):
            notes.append(str(item["manual_notes"]))
        if item.get("status") == "inferred":
            notes.append("[suy luận - chờ xác nhận]")
        col_ex = item.get("denormalization_exception")
        if isinstance(col_ex, dict) and col_ex.get("reason"):
            notes.append(f"[Ngoại lệ phi chuẩn hóa: {col_ex['reason']}]")
        if notes:
            return f"{desc} {' '.join(notes)}".strip()
        return desc
    if key == "primary_key_summary":
        return _format_pk_summary(item)
    if key == "foreign_keys_summary":
        return _format_fk_summary(item)
    if key == "unique_constraints_summary":
        return _format_unique_summary(item)
    if key == "check_constraints_summary":
        return _format_check_summary(item)
    if key == "all_constraints_summary":
        sections = [
            ("PK", _format_pk_summary(item)),
            ("FK", _format_fk_summary(item)),
        ]
        lines = [f"{lbl}: {val}" for lbl, val in sections if val]
        lines.extend(
            value for value in (_format_unique_summary(item), _format_check_summary(item)) if value
        )
        return "\n".join(lines)
    if key == "index_columns_summary":
        return ", ".join(item.get("columns") or [])
    if key == "index_detail":
        cols = ", ".join(item.get("columns") or [])
        meta: list[str] = []
        if item.get("index_type"):
            meta.append(str(item["index_type"]))
        if item.get("unique"):
            meta.append("UNIQUE")
        if item.get("where"):
            meta.append(f"WHERE {item['where']}")
        base = f"{cols} ({', '.join(meta)})" if meta else cols
        if item.get("reason"):
            return f"{base} — {item['reason']}"
        return base
    if key == "partition_summary":
        return _format_partition_summary(item)
    if key == "functional_dependencies_summary":
        return _format_fd_summary(item)
    if key == "denormalization_summary":
        return _format_denorm_summary(item)
    if key == "triggers_summary":
        return _format_triggers_summary(item)
    if key == "findings_summary":
        findings = item.get("findings") if "findings" in item else []
        if not isinstance(findings, list):
            return ""
        return "; ".join(
            f"[{f.get('rule_id', '')}] {f.get('target', '')}: {f.get('message', '')}"
            for f in findings
        )
    return None


def _resolve_path(
    root: Any,
    path_expr: str | None,
    *,
    parent_item: Any = None,
    index0: int = 0,
) -> tuple[bool, Any]:
    """Resolve a dot-path or `$derived.*` expression against an IR object."""
    if not path_expr:
        return False, None
    if path_expr.startswith("$"):
        val = _resolve_derived(path_expr, root, parent_item=parent_item, index0=index0)
        return (val is not None), val

    curr = root
    for segment in path_expr.split("."):
        if isinstance(curr, dict) and segment in curr:
            curr = curr[segment]
        elif isinstance(curr, list) and segment.isdigit():
            idx = int(segment)
            if 0 <= idx < len(curr):
                curr = curr[idx]
            else:
                return False, None
        else:
            return False, None
    return (curr is not None and not (isinstance(curr, str) and not curr.strip())), curr


def _stringify_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "Y" if val else "N"
    if isinstance(val, list):
        return ", ".join(_stringify_value(v) for v in val)
    return str(val)


# ---------------------------------------------------------------------------
# Formatting-Preserving OOXML / python-docx Helpers
# ---------------------------------------------------------------------------


XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _set_t_element_text(t_el: Any, text: str) -> None:
    parts = re.split(r"(\n|\t)", text.replace("\r\n", "\n").replace("\r", "\n"))
    t_el.text = parts[0]
    t_el.set(XML_SPACE, "preserve")
    anchor = t_el
    for part in parts[1:]:
        child = OxmlElement("w:br" if part == "\n" else "w:tab" if part == "\t" else "w:t")
        if child.tag == qn("w:t"):
            child.text = part
            child.set(XML_SPACE, "preserve")
        anchor.addnext(child)
        anchor = child


def _set_run_text_preserving_children(run: Any, new_text: str) -> None:
    """Replace textual content, retaining formatting, fields, drawings and page breaks."""
    nodes = list(run._r)
    textual = [
        n
        for n in nodes
        if n.tag in {qn("w:t"), qn("w:tab")}
        or (n.tag == qn("w:br") and n.get(qn("w:type")) != "page")
    ]
    index = nodes.index(textual[0]) if textual else len(nodes)
    for node in textual:
        run._r.remove(node)
    t_el = OxmlElement("w:t")
    run._r.insert(min(index, len(run._r)), t_el)
    _set_t_element_text(t_el, new_text)


def _replace_token_in_paragraph(para: Paragraph, token: str, replacement: str) -> bool:
    """Replace only original text-node spans, preserving runs and non-text OOXML."""
    if not token:
        raise DocxBuildError("Replacement token must not be empty.")
    original = ""
    spans = []
    for node in para._p.iter():
        if node.tag == qn("w:t"):
            start = len(original)
            original += node.text or ""
            spans.append((node, start, len(original)))
        elif node.tag in {qn("w:br"), qn("w:tab")}:
            original += "\t" if node.tag == qn("w:tab") else "\n"
    matches = list(re.finditer(re.escape(token), original))
    for match in reversed(matches):
        overlapping = [span for span in spans if span[2] > match.start() and span[1] < match.end()]
        if not overlapping:
            continue
        first, first_start, _ = overlapping[0]
        last, last_start, _ = overlapping[-1]
        if first is last:
            text = first.text or ""
            _set_t_element_text(
                first,
                text[: match.start() - first_start]
                + replacement
                + text[match.end() - first_start :],
            )
        else:
            prefix = (first.text or "")[: match.start() - first_start]
            suffix = (last.text or "")[match.end() - last_start :]
            _set_t_element_text(first, prefix + replacement)
            _set_t_element_text(last, suffix)
            for node, _, _ in overlapping[1:-1]:
                node.text = ""
    return bool(matches)


def _set_paragraph_text_preserving_format(para: Paragraph, new_text: str) -> None:
    """Set paragraph text while keeping paragraph style, `<w:rPr>`, breaks, tabs & drawings."""
    runs = [Run(el, para) for el in para._p.iter(qn("w:r"))]
    if not runs:
        para.add_run(new_text)
        return

    text_runs: list[Any] = []
    for run in runs:
        has_drawing_or_field = (
            run._r.find(qn("w:drawing")) is not None or run._r.find(qn("w:fldChar")) is not None
        )
        if not has_drawing_or_field:
            text_runs.append(run)

    if not text_runs:
        para.add_run(new_text)
        return

    _set_run_text_preserving_children(text_runs[0], new_text)
    for extra in text_runs[1:]:
        _set_run_text_preserving_children(extra, "")


def _strip_paragraph_numbering(para: Paragraph) -> None:
    """Remove Word `<w:numPr>` auto-numbering and reset inherited first-line indent."""
    ppr = para._p.find(qn("w:pPr"))
    if ppr is None:
        return
    num_pr = ppr.find(qn("w:numPr"))
    if num_pr is not None:
        ppr.remove(num_pr)
        # Explicitly zero left/firstLine indent so `<w:docDefaults>` first-line indents
        # do not push explicit row numbers outside narrow TT/STT cells.
        ind = ppr.find(qn("w:ind"))
        if ind is None:
            ind = ppr.get_or_add_ind()
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:firstLine"), "0")
        if qn("w:hanging") in ind.attrib:
            del ind.attrib[qn("w:hanging")]


def _set_cell_text_preserving_format(
    cell: Any,
    new_text: str,
    *,
    replace_token: str | None = None,
    strip_auto_numbering: bool = False,
) -> None:
    """Populate a table cell while preserving existing paragraph/run/cell formatting."""
    if cell._tc.getroottree().getroot().tag not in {qn("w:document"), qn("w:hdr"), qn("w:ftr")}:
        raise DocxBuildError("Cell target was removed by an earlier mapping operation.")
    if not cell.paragraphs:
        cell.text = new_text
        return
    if strip_auto_numbering:
        for para in cell.paragraphs:
            _strip_paragraph_numbering(para)
    if replace_token:
        for para in cell.paragraphs:
            if _replace_token_in_paragraph(para, replace_token, new_text):
                return
    _set_paragraph_text_preserving_format(cell.paragraphs[0], new_text)
    for extra_para in cell.paragraphs[1:]:
        _set_paragraph_text_preserving_format(extra_para, "")


def _strip_bookmarks_in_element(el: Any) -> None:
    """Remove bookmark markers inside cloned OOXML elements to avoid duplicate bookmark IDs."""
    for tag in (qn("w:bookmarkStart"), qn("w:bookmarkEnd")):
        for bm in list(el.iter(tag)):
            parent = bm.getparent()
            if parent is not None:
                parent.remove(bm)


def _enable_update_fields_on_open(doc: Document) -> None:
    """Ask Word to prompt for TOC/field refresh on open (python-docx cannot calculate fields)."""
    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        el = OxmlElement("w:updateFields")
        el.set(qn("w:val"), "true")
        settings.append(el)


def _story(doc: Document, target: str) -> tuple[Any, str]:
    match = re.fullmatch(r"(header|footer):(\d+):(default|first|even):(.+)", target)
    if not match:
        return doc, target
    kind, index, variant, ref = match.groups()
    prefix = {"default": "", "first": "first_page_", "even": "even_page_"}[variant]
    return getattr(doc.sections[int(index)], prefix + kind), ref


def _unique_ooxml_ids(doc: Document) -> None:
    """Repair IDs after cloning across body and header/footer XML parts."""
    roots = [doc.element]
    roots.extend(
        part.element
        for part in doc.part.related_parts.values()
        if hasattr(part, "element") and part is not doc.part
    )
    seen: dict[str, set[str]] = {}
    for root in roots:
        for node in root.iter():
            attr = None
            if node.tag == qn("wp:docPr"):
                attr = "id"
            elif node.tag == qn("w:id") and node.getparent().tag == qn("w:sdtPr"):
                attr = qn("w:val")
            if attr:
                values = seen.setdefault(node.tag, set())
                value = node.get(attr, "")
                if not value or value in values:
                    value = str(max((int(v) for v in values if v.isdigit()), default=0) + 1)
                    node.set(attr, value)
                values.add(value)
            para_id = "{http://schemas.microsoft.com/office/word/2010/wordml}paraId"
            if para_id in node.attrib:
                values = seen.setdefault(para_id, set())
                value = node.get(para_id)
                if value in values:
                    value = f"{max((int(v, 16) for v in values), default=0) + 1:08X}"
                    node.set(para_id, value)
                values.add(value)


def _validate_update_confirmation(ir: dict, mapping: dict, previous: Path) -> None:
    confirmation = (mapping.get("update_context") or {}).get("confirmation") or {}
    if not (confirmation.get("approved_by") or confirmation.get("approval_reference")):
        raise DocxBuildError("Update requires user confirmation of the concrete change summary.")
    if confirmation.get("previous_docx_sha256") != compute_file_sha256(previous):
        raise DocxBuildError("Update confirmation does not match the previous DOCX.")
    if confirmation.get("proposed_ir_sha256") != compute_content_hash(ir):
        raise DocxBuildError("Update confirmation is stale: proposed IR changed after approval.")


def _populate_table_rows_on_table(
    tbl: Table,
    items: list[Any],
    *,
    template_row_index: int,
    columns_spec: list[dict[str, Any]],
    parent_item: Any,
    empty_behavior: str = "keep_empty_row",
    empty_row_values: dict[str, str] | None = None,
    preserve_existing_rows: bool = False,
    sample_row_end: int | None = None,
) -> int:
    """Clone `template_row_index` once per item, preserving row/cell formatting and widths.

    When `preserve_existing_rows=True` (Update Mode append), clones are appended after
    `template_row_index` and the existing row is kept intact.
    """
    resolved_idx = (
        template_row_index if template_row_index >= 0 else len(tbl.rows) + template_row_index
    )
    if resolved_idx < 0 or resolved_idx >= len(tbl.rows):
        raise DocxBuildError(
            f"template_row_index={template_row_index} out of range for table "
            f"with {len(tbl.rows)} row(s)."
        )

    proto_tr = tbl.rows[resolved_idx]._tr
    tbl_el = tbl._tbl
    if sample_row_end is not None and not preserve_existing_rows:
        if not resolved_idx <= sample_row_end < len(tbl.rows):
            raise DocxBuildError("sample_row_end must include prototype within the table.")
        for row in list(tbl.rows)[resolved_idx + 1 : sample_row_end + 1]:
            tbl_el.remove(row._tr)
    for _node in proto_tr.iter(qn("w:vMerge")):
        raise DocxBuildError(
            "Repeating data rows with vertical merges need an explicit block mapping."
        )

    if not items:
        if preserve_existing_rows:
            return 0
        if empty_behavior == "remove_template_row":
            tbl_el.remove(proto_tr)
            return 0
        # Keep prototype row populated with optional empty_row_values (or cleared tokens)
        row = tbl.rows[resolved_idx]
        for c_idx, cell in enumerate(row.cells):
            fallback = _stringify_value((empty_row_values or {}).get(str(c_idx), ""))
            _set_cell_text_preserving_format(cell, fallback, strip_auto_numbering=True)
        return 0

    insert_after_el = proto_tr
    for item_idx, item in enumerate(items):
        cloned_tr = copy.deepcopy(proto_tr)
        _strip_bookmarks_in_element(cloned_tr)
        if preserve_existing_rows:
            insert_after_el.addnext(cloned_tr)
            insert_after_el = cloned_tr
            new_row = tbl.rows[resolved_idx + 1 + item_idx]
        else:
            proto_tr.addprevious(cloned_tr)
            new_row = tbl.rows[resolved_idx + item_idx]

        written_cells = set()
        for col_spec in columns_spec:
            c_idx = int(col_spec["col_index"])
            if c_idx < 0 or c_idx >= len(new_row.cells):
                raise DocxBuildError(
                    f"col_index={c_idx} out of range for table row with {len(new_row.cells)} cells."
                )
            cell_element = new_row.cells[c_idx]._tc
            if cell_element in written_cells:
                raise DocxBuildError("Multiple mappings target the same horizontally merged cell.")
            written_cells.add(cell_element)
            if "literal" in col_spec:
                val_str = _stringify_value(col_spec["literal"])
            else:
                found, raw_val = _resolve_path(
                    item,
                    col_spec.get("source"),
                    parent_item=parent_item,
                    index0=item_idx,
                )
                if found:
                    val_str = _stringify_value(raw_val)
                else:
                    val_str = _stringify_value(col_spec.get("default_if_missing", "chưa cấp"))
            _set_cell_text_preserving_format(
                new_row.cells[c_idx],
                val_str,
                replace_token=col_spec.get("replace_token"),
                strip_auto_numbering=(
                    bool(col_spec.get("strip_auto_numbering"))
                    or col_spec.get("source") in {"$index1", "$index0", "row_index", "index"}
                ),
            )

    if not preserve_existing_rows:
        tbl_el.remove(proto_tr)
    return len(items)


def _compute_available_image_box_inches(
    doc: Document,
    para: Paragraph | None = None,
) -> tuple[float, float]:
    """Return `(available_width_in, available_height_in)` from the document's section margins."""
    default_w, default_h = 6.2, 8.0
    if not doc.sections:
        return default_w, default_h
    sec = doc.sections[0]
    if para is not None:
        # A paragraph-level sectPr closes the preceding section, not the following one.
        ancestor = para._p
        while ancestor.getparent() is not doc.element.body and ancestor.getparent() is not None:
            ancestor = ancestor.getparent()
        for element in [ancestor, *ancestor.itersiblings()]:
            sect = (
                element.find(f".//{qn('w:sectPr')}") if element.tag != qn("w:sectPr") else element
            )
            if sect is not None:
                sec = next((s for s in doc.sections if s._sectPr is sect), sec)
                break
    try:
        page_w = float(sec.page_width.inches) if sec.page_width else 8.27
        left_m = float(sec.left_margin.inches) if sec.left_margin else 1.0
        right_m = float(sec.right_margin.inches) if sec.right_margin else 0.8
        page_h = float(sec.page_height.inches) if sec.page_height else 11.69
        top_m = float(sec.top_margin.inches) if sec.top_margin else 0.8
        bottom_m = float(sec.bottom_margin.inches) if sec.bottom_margin else 0.85
        avail_w = max(1.0, page_w - left_m - right_m)
        if para is not None:
            for indent in (para.paragraph_format.left_indent, para.paragraph_format.right_indent):
                if indent is not None:
                    avail_w -= max(0, indent.inches)
            for cell in para._p.iterancestors(qn("w:tc")):
                width = cell.find(f"{qn('w:tcPr')}/{qn('w:tcW')}")
                if width is not None and width.get(qn("w:type")) == "dxa":
                    avail_w = min(avail_w, max(0.1, int(width.get(qn("w:w"))) / 1440 - 0.16))
        avail_w = max(0.1, avail_w)
        # Reserve vertical breathing room for section heading + diagram caption
        avail_h = max(1.5, page_h - top_m - bottom_m - 1.5)
        return avail_w, avail_h
    except (AttributeError, TypeError, ValueError):
        return default_w, default_h


def _fit_image_dimensions_inches(
    px_w: int,
    px_h: int,
    *,
    avail_w: float,
    avail_h: float,
    max_width_inches: float | None = None,
    dpi: float = 192.0,
) -> tuple[float, float]:
    """Compute aspect-ratio-preserving `(width_in, height_in)` bounded by page width & height."""
    aspect = px_w / px_h
    natural_w = px_w / dpi
    target_w = min(avail_w, max_width_inches) if max_width_inches else avail_w
    # Avoid upscaling small images while always fitting wide images inside the page width.
    width_in = min(target_w, natural_w) if natural_w < target_w else target_w
    height_in = width_in / aspect
    if height_in > avail_h:
        height_in = avail_h
        width_in = height_in * aspect
    return width_in, height_in


def _collect_embedded_image_hashes(doc: Document) -> tuple[int, set[str]]:
    """Return `(drawing_count, set_of_embedded_image_sha256)` for all drawings in document body."""
    blip_tag = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
    r_embed_attr = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    drawing_count = 0
    hashes: set[str] = set()
    for drawing in doc.element.body.iter(qn("w:drawing")):
        drawing_count += 1
        for blip in drawing.iter(blip_tag):
            rel_id = blip.get(r_embed_attr)
            if rel_id and rel_id in doc.part.rels:
                blob = doc.part.rels[rel_id].target_part.blob
                hashes.add(hashlib.sha256(blob).hexdigest())
    return drawing_count, hashes


def _image_inventory(root: Any, part: Any) -> Counter:
    result: Counter = Counter()
    for drawing in root.iter(qn("w:drawing")):
        for blip in drawing.iter(qn("a:blip")):
            rel = part.rels.get(blip.get(qn("r:embed")))
            if rel is not None and not rel.is_external:
                result[hashlib.sha256(rel.target_part.blob).hexdigest()] += 1
    return result


def _replaced_artwork(doc: Document, mapping: dict) -> tuple[int, Counter]:
    targets = []
    for op in mapping.get("operations", []):
        if op.get("op") in {"insert_erd_image", "remove_paragraph"}:
            story, ref = _story(doc, str(op.get("target", "")))
            match = _PARA_REF_RE.fullmatch(ref)
            if match:
                targets.append((story.paragraphs[int(match[1])]._p, story.part))
        elif op.get("op") == "repeat_block":
            elements = _resolve_block_elements(doc, op["block"], inspect_template_from_doc(doc))
            paragraphs = [el for el in elements if el.tag == qn("w:p")]
            for sub in op.get("item_operations", []):
                match = _PARA_REF_RE.fullmatch(str(sub.get("relative_ref", "")))
                if sub.get("op") == "insert_erd_image" and match:
                    targets.append((paragraphs[int(match[1])], doc.part))
    count = 0
    inventory: Counter = Counter()
    seen = set()
    for root, part in targets:
        if root in seen:
            continue
        seen.add(root)
        count += sum(1 for _ in root.iter(qn("w:drawing")))
        inventory.update(_image_inventory(root, part))
    return count, inventory


def inspect_template_from_doc(doc: Document) -> dict:
    """Minimal bookmark spans for resolving mapped source blocks in artwork QA."""
    opened = {}
    bookmarks = []
    for index, child in enumerate(doc.element.body):
        for node in child.iter():
            if node.tag == qn("w:bookmarkStart"):
                opened[node.get(qn("w:id"))] = (node.get(qn("w:name")), index)
            elif node.tag == qn("w:bookmarkEnd"):
                start = opened.pop(node.get(qn("w:id")), None)
                if start:
                    bookmarks.append(
                        {"name": start[0], "start_body_index": start[1], "end_body_index": index}
                    )
    return {"bookmarks": bookmarks}


def _mark_table_scope(doc: Document, elements: list[Any], key: str) -> None:
    paragraphs = [p for el in elements for p in el.iter(qn("w:p"))]
    if not paragraphs:
        return
    ident = str(
        max(
            (
                int(n.get(qn("w:id")))
                for n in doc.element.iter(qn("w:bookmarkStart"))
                if (n.get(qn("w:id")) or "").isdigit()
            ),
            default=0,
        )
        + 1
    )
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), ident)
    start.set(qn("w:name"), "dbdesign_" + hashlib.sha256(key.encode()).hexdigest()[:20])
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), ident)
    paragraphs[0].append(start)
    paragraphs[-1].append(end)


def _table_document_scope(
    doc: Document,
    key: str,
    name: str,
    *,
    single_table: bool = False,
) -> tuple[str, list[list[str]], list[str]]:
    """Locate the actual per-table section; never borrow a column from another table."""
    children = list(doc.element.body)
    bookmark = "dbdesign_" + hashlib.sha256(key.encode()).hexdigest()[:20]
    start = end = None
    bookmark_id = None
    for index, child in enumerate(children):
        for node in child.iter(qn("w:bookmarkStart")):
            if node.get(qn("w:name")) == bookmark:
                start, bookmark_id = index, node.get(qn("w:id"))
        if bookmark_id is not None:
            for node in child.iter(qn("w:bookmarkEnd")):
                if node.get(qn("w:id")) == bookmark_id:
                    end = index
    if start is None or end is None:
        # For externally authored documents, accept a dedicated table heading.
        pattern = re.compile(r"(?<![\w.])" + re.escape(key) + r"(?!\w)")
        for index, child in enumerate(children):
            if child.tag != qn("w:p"):
                continue
            text = "".join(n.text or "" for n in child.iter(qn("w:t")))
            paragraph = Paragraph(child, doc)
            if pattern.search(text) and (
                text.strip() in {key, name}
                or (paragraph.style and paragraph.style.name.startswith("Heading"))
                or re.match(r"(?i)^\s*(bảng|table)\s", text)
            ):
                start = index
                end = len(children) - 1
                for following in range(index + 1, len(children)):
                    node = children[following]
                    if node.tag == qn("w:p"):
                        p = Paragraph(node, doc)
                        if p.style and p.style.name.startswith("Heading"):
                            end = following - 1
                            break
                break
    if single_table and bookmark_id is None:
        start, end = 0, len(children) - 1
    if start is None or end is None:
        return "", [], []
    elements = children[start : end + 1]
    text = "\n".join(
        "".join(n.text or "" for n in p.iter(qn("w:t")))
        for el in elements
        for p in el.iter(qn("w:p"))
    )
    rows = []
    for el in elements:
        for row in el.iter(qn("w:tr")):
            rows.append(
                [
                    "".join(t.text or "" for t in cell.iter(qn("w:t"))).strip()
                    for cell in row.findall(qn("w:tc"))
                ]
            )
    prose = [
        "".join(n.text or "" for n in el.iter(qn("w:t"))) for el in elements if el.tag == qn("w:p")
    ]
    return text, rows, prose


def _verify_untouched_table_content(
    source_tables: list[Table],
    output_tables: list[Table],
    operations: list[dict],
    report: DocxQAReport,
) -> None:
    changed = {}
    for operation in operations:
        match = re.match(r"tbl:(\d+)", str(operation.get("target", "")))
        if not match:
            continue
        index = int(match[1])
        table = source_tables[index]
        cells, rows = changed.setdefault(index, (set(), set()))
        name = operation.get("op")
        if name == "set_table_cell":
            cell_match = _CELL_REF_RE.fullmatch(operation["target"])
            _, ri, ci = map(int, cell_match.groups())
            cells.add(table.rows[ri].cells[ci]._tc)
        elif name == "populate_table_rows" and not operation.get("preserve_existing_rows"):
            start = int(operation.get("template_row_index", 1))
            if start < 0:
                start += len(table.rows)
            end = int(operation.get("sample_row_end", start))
            rows.update(row._tr for row in list(table.rows)[start : end + 1])
        elif name == "remove_table_row":
            row_index = int(operation["target"].rsplit(":r", 1)[1])
            rows.add(table.rows[row_index]._tr)
    row_inventory = Counter(str(row._tr.xml) for table in output_tables for row in table.rows)
    cell_inventory = Counter(
        str(cell.xml)
        for table in output_tables
        for row in table.rows
        for cell in row._tr.findall(qn("w:tc"))
    )
    for index, (changed_cells, changed_rows) in changed.items():
        for row in source_tables[index].rows:
            if row._tr in changed_rows:
                continue
            if any(cell in changed_cells for cell in row._tr.findall(qn("w:tc"))):
                for cell in row._tr.findall(qn("w:tc")):
                    if cell in changed_cells:
                        continue
                    key = str(cell.xml)
                    if cell_inventory[key] <= 0:
                        report.add_error(
                            "DOCX-MANUAL-CONTENT-LOST",
                            f"tbl:{index}",
                            "An untouched cell in a modified table disappeared.",
                        )
                    cell_inventory[key] -= 1
            else:
                key = str(row._tr.xml)
                if row_inventory[key] <= 0:
                    report.add_error(
                        "DOCX-MANUAL-CONTENT-LOST",
                        f"tbl:{index}",
                        "An untouched row in a modified table disappeared.",
                    )
                row_inventory[key] -= 1


def _el_xml(el: Any) -> str:
    return str(el.xml) if hasattr(el, "xml") else etree.tostring(el, encoding="unicode")


def _verify_untouched_content(
    previous: Document, output: Document, mapping: dict, report: DocxQAReport
) -> None:
    """Compare unchanged source blocks rather than relying on optional snippet lists."""
    excluded = set()
    inspection = inspect_template_from_doc(previous)
    children = list(previous.element.body)
    for op in mapping.get("operations", []):
        target = str(op.get("target", ""))
        if target.startswith(("header:", "footer:")):
            continue
        if op.get("op") == "repeat_block":
            excluded.update(_resolve_block_elements(previous, op["block"], inspection))
        elif target.startswith("p:"):
            match = _PARA_REF_RE.fullmatch(target)
            if match:
                excluded.add(previous.paragraphs[int(match[1])]._p)
        elif target.startswith("tbl:"):
            match = re.match(r"tbl:(\d+)", target)
            if match:
                excluded.add(previous.tables[int(match[1])]._tbl)
    inventory = Counter(_el_xml(el) for el in output.element.body)
    for el in children:
        if el not in excluded and el.tag not in {qn("w:bookmarkStart"), qn("w:bookmarkEnd")}:
            el_key = _el_xml(el)
            if inventory[el_key] == 0:
                report.add_error(
                    "DOCX-MANUAL-CONTENT-LOST",
                    "previous.body",
                    "An untouched previous document block changed or disappeared.",
                )
            else:
                inventory[el_key] -= 1
    _verify_untouched_table_content(
        previous.tables,
        output.tables,
        mapping.get("operations", []),
        report,
    )
    # Headers/footers are compared individually, excluding only explicitly mapped blocks.
    for section_index, section in enumerate(previous.sections):
        if section_index >= len(output.sections):
            continue
        for kind in ("header", "footer"):
            for variant, prefix in (
                ("default", ""),
                ("first", "first_page_"),
                ("even", "even_page_"),
            ):
                source_story = getattr(section, prefix + kind)
                dest_story = getattr(output.sections[section_index], prefix + kind)
                if source_story.is_linked_to_previous and dest_story.is_linked_to_previous:
                    continue
                excluded_story = set()
                ref_prefix = f"{kind}:{section_index}:{variant}:"
                for op in mapping.get("operations", []):
                    target = str(op.get("target", ""))
                    if target.startswith(ref_prefix):
                        ref = target[len(ref_prefix) :]
                        match = _PARA_REF_RE.fullmatch(ref)
                        if match:
                            excluded_story.add(source_story.paragraphs[int(match[1])]._p)
                        match = re.match(r"tbl:(\d+)", ref)
                        if match:
                            excluded_story.add(source_story.tables[int(match[1])]._tbl)
                remaining = Counter(_el_xml(el) for el in dest_story._element)
                for el in source_story._element:
                    el_key = _el_xml(el)
                    if el not in excluded_story and remaining[el_key] == 0:
                        report.add_error(
                            "DOCX-MANUAL-CONTENT-LOST",
                            ref_prefix,
                            "Untouched header/footer content was not preserved.",
                        )
                    remaining[el_key] -= 1
                story_ops = [
                    dict(op, target=op["target"][len(ref_prefix) :])
                    for op in mapping.get("operations", [])
                    if str(op.get("target", "")).startswith(ref_prefix)
                ]
                _verify_untouched_table_content(
                    source_story.tables,
                    dest_story.tables,
                    story_ops,
                    report,
                )


def _apply_paragraph_op(
    para: Paragraph,
    op_spec: dict[str, Any],
    context: Any,
    *,
    doc: Document | None = None,
    workspace_root: Path | None = None,
    parent_item: Any = None,
    index0: int = 0,
    report: DocxQAReport,
) -> bool:
    """Apply a paragraph population operation, returning True if applied."""
    op_name = op_spec["op"]
    op_id = op_spec.get("id") or op_spec.get("target") or op_spec.get("relative_ref") or op_name
    required = bool(op_spec.get("required", False))

    if op_name == "mark_erd_pending":
        text = op_spec.get("text") or "[ERD pending — diagram rendering required before review]"
        token = op_spec.get("token")
        if token:
            if not _replace_token_in_paragraph(para, token, text):
                _set_paragraph_text_preserving_format(para, text)
        else:
            _set_paragraph_text_preserving_format(para, text)
        return True

    if op_name == "insert_erd_image":
        found, img_path_raw = _resolve_path(
            context, op_spec.get("source"), parent_item=parent_item, index0=index0
        )
        img_path = (
            resolve_workspace_path(img_path_raw, workspace_root) if found and img_path_raw else None
        )
        if img_path is not None and not is_safe_workspace_path(img_path, workspace_root):
            report.add_error(
                "DOCX-ERD-PATH-UNSAFE",
                op_id,
                f"ERD image path '{img_path_raw}' resolves outside the allowed workspace.",
            )
            return False

        if img_path is not None and img_path.is_file():
            try:
                from PIL import Image, UnidentifiedImageError

                with Image.open(img_path) as img:
                    if img.width * img.height > 64_000_000:
                        raise ValueError("ERD PNG exceeds the 64 million pixel export budget")
                    img.verify()
                with Image.open(img_path) as img:
                    if img.format != "PNG":
                        raise ValueError(f"Expected PNG image, got {img.format}")
                    px_w, px_h = img.size
                    if px_w <= 0 or px_h <= 0:
                        raise ValueError(f"Invalid image dimensions {px_w}x{px_h}")
                    image_dpi = img.info.get("dpi", (192.0, 192.0))[0]
            except (
                ImportError,
                OSError,
                UnidentifiedImageError,
                ValueError,
                Image.DecompressionBombError,
            ) as exc:
                report.add_error(
                    "DOCX-ERD-IMAGE-INVALID",
                    op_id,
                    f"Cannot embed invalid ERD PNG '{img_path.name}': {exc}",
                )
                return False

            avail_w, avail_h = (
                _compute_available_image_box_inches(doc, para) if doc is not None else (6.2, 8.0)
            )
            max_w_raw = op_spec.get("max_width_inches") or op_spec.get("width_inches")
            max_w = float(max_w_raw) if max_w_raw is not None else None
            fit_w, fit_h = _fit_image_dimensions_inches(
                px_w,
                px_h,
                avail_w=avail_w,
                avail_h=avail_h,
                max_width_inches=max_w,
                dpi=image_dpi if image_dpi > 0 else 192.0,
            )

            # An image insertion explicitly replaces drawings only at its mapped slot.
            for drawing in list(para._p.iter(qn("w:drawing"))):
                drawing.getparent().remove(drawing)
            para.paragraph_format.line_spacing = 1.0
            token = op_spec.get("token")
            if token:
                _replace_token_in_paragraph(para, token, "")
            else:
                _set_paragraph_text_preserving_format(para, "")
            para.add_run().add_picture(str(img_path), width=Inches(fit_w))

            erd_id = context.get("id") if isinstance(context, dict) else op_id
            report.embedded_erd_blocks.append(
                {
                    "op_id": str(op_id),
                    "erd_id": str(erd_id or op_id),
                    "image_path": str(img_path),
                    "image_sha256": compute_file_sha256(img_path),
                    "pixel_size": [px_w, px_h],
                    "embedded_width_inches": round(fit_w, 3),
                    "embedded_height_inches": round(fit_h, 3),
                    "available_width_inches": round(avail_w, 3),
                    "has_drawing_in_block": para._p.find(f".//{qn('w:drawing')}") is not None,
                }
            )
            return True

        fallback = op_spec.get("pending_text") or "[ERD image pending]"
        token = op_spec.get("token")
        if token:
            if not _replace_token_in_paragraph(para, token, fallback):
                _set_paragraph_text_preserving_format(para, fallback)
        else:
            _set_paragraph_text_preserving_format(para, fallback)
        report.add_warning(
            "DOCX-ERD-PENDING",
            op_id,
            "ERD image file unavailable; inserted explicit pending marker instead of fabricating.",
        )
        return True

    if op_name == "replace_paragraph_token":
        replacements = op_spec.get("replacements")
        if not replacements:
            replacements = [
                {
                    "token": op_spec["token"],
                    **{
                        key: op_spec[key]
                        for key in ("source", "literal", "default_if_missing")
                        if key in op_spec
                    },
                }
            ]
        all_ok = True
        for rep in replacements:
            token = rep["token"]
            if "literal" in rep:
                val_str = _stringify_value(rep["literal"])
            else:
                found, raw_val = _resolve_path(
                    context, rep.get("source"), parent_item=parent_item, index0=index0
                )
                if found and _stringify_value(raw_val) != "":
                    val_str = _stringify_value(raw_val)
                elif "default_if_missing" in rep and rep["default_if_missing"] is not None:
                    val_str = str(rep["default_if_missing"])
                elif found:
                    val_str = ""
                else:
                    if required:
                        report.add_error(
                            "DOCX-MISSING-VALUE",
                            op_id,
                            f"Required source '{rep.get('source')}' missing for token '{token}'.",
                        )
                    else:
                        report.add_warning(
                            "DOCX-OPTIONAL-MISSING",
                            op_id,
                            f"Optional source '{rep.get('source')}' unavailable for '{token}'.",
                        )
                    val_str = "chưa cấp"
            if not _replace_token_in_paragraph(para, token, val_str):
                all_ok = False
                msg = f"Token '{token}' not found in target paragraph '{op_id}'."
                if required:
                    report.add_error("DOCX-TOKEN-MISSING", op_id, msg)
                else:
                    report.add_warning("DOCX-TOKEN-MISSING", op_id, msg)
        return all_ok

    if op_name == "set_paragraph_text":
        if "literal" in op_spec:
            val_str = _stringify_value(op_spec["literal"])
        else:
            found, raw_val = _resolve_path(
                context, op_spec.get("source"), parent_item=parent_item, index0=index0
            )
            if found and _stringify_value(raw_val) != "":
                val_str = _stringify_value(raw_val)
            elif "default_if_missing" in op_spec and op_spec["default_if_missing"] is not None:
                val_str = _stringify_value(op_spec["default_if_missing"])
            elif found:
                val_str = ""
            else:
                if required:
                    report.add_error(
                        "DOCX-MISSING-VALUE",
                        op_id,
                        f"Required source '{op_spec.get('source')}' is missing in Design IR.",
                    )
                val_str = "chưa cấp"
        if op_spec.get("replace_token"):
            if not _replace_token_in_paragraph(para, op_spec["replace_token"], val_str):
                _set_paragraph_text_preserving_format(para, val_str)
        else:
            _set_paragraph_text_preserving_format(para, val_str)
        return True

    raise DocxBuildError(f"Unsupported paragraph operation '{op_name}' in '{op_id}'.")


# ---------------------------------------------------------------------------
# Build Entrypoint
# ---------------------------------------------------------------------------


def _resolve_block_elements(
    doc: Document,
    block_spec: dict[str, Any],
    inspection: dict[str, Any],
) -> list[Any]:
    """Resolve a repeating block definition to its contiguous top-level body XML elements."""
    body = doc.element.body
    body_children = list(body)

    if "bookmark" in block_spec and block_spec["bookmark"]:
        bm_name = block_spec["bookmark"]
        matched = [b for b in inspection["bookmarks"] if b["name"] == bm_name]
        if not matched:
            raise DocxBuildError(f"Bookmark '{bm_name}' not found in template.")
        start_idx = matched[0]["start_body_index"]
        end_idx = matched[0]["end_body_index"]
    else:
        start_idx = int(block_spec["start_body_index"])
        end_idx = int(block_spec["end_body_index"])

    if start_idx < 0 or end_idx >= len(body_children) or start_idx > end_idx:
        raise DocxBuildError(
            f"Repeating block range [{start_idx}, {end_idx}] is out of bounds "
            f"(body elements: {len(body_children)})."
        )

    elements = [
        el for el in body_children[start_idx : end_idx + 1] if el.tag in {qn("w:p"), qn("w:tbl")}
    ]
    if not elements:
        raise DocxBuildError(
            f"Repeating block range [{start_idx}, {end_idx}] contains no paragraphs or tables."
        )
    return elements


def build_docx(
    ir: dict[str, Any],
    template_path: str | Path,
    mapping: dict[str, Any],
    output_path: str | Path,
    *,
    workspace_root: Path | None = None,
    previous_docx_path: str | Path | None = None,
) -> DocxQAReport:
    """Validate IR & mapping, copy template, apply explicit mapping, and run Document QA."""
    tpl_path = _validate_docx_path(Path(template_path), label="Template")
    out_path = Path(output_path)

    # Reject output paths that would overwrite the source template or previous TKCSDL DOCX.
    if tpl_path.resolve() == out_path.resolve():
        raise DocxBuildError(
            f"Refusing to overwrite original template '{tpl_path}'. Specify a separate output path."
        )
    update_ctx = mapping.get("update_context") or {}
    prev_raw = previous_docx_path or update_ctx.get("previous_docx_path")
    prev_path = Path(str(prev_raw)) if prev_raw else None
    if prev_path is not None:
        _validate_docx_path(prev_path, label="Previous DOCX")
        if prev_path.resolve() == out_path.resolve():
            raise DocxBuildError(
                f"Refusing to overwrite previous DOCX '{prev_path}'. "
                "Specify a separate output path."
            )
        _validate_update_confirmation(ir, mapping, prev_path)
        if compute_file_sha256(prev_path) != compute_file_sha256(tpl_path):
            raise DocxBuildError(
                "Update must populate the inspected previous DOCX copy to preserve manual content. "
                "Use previous DOCX as --template after checking standard-template structure."
            )

    # 1. Validate Design IR before touching the document.
    ir_report = evaluate_qa(ir, stage="design")
    if not ir_report.passed:
        err_summary = "; ".join(e.format_line() for e in ir_report.errors)
        raise DocxBuildError(f"Design IR failed design-stage QA: {err_summary}")

    for table in ir.get("tables", []):
        for column in table.get("columns", []):
            if "chưa cấp" in format_data_type(column):
                raise DocxBuildError(
                    f"Input type/bounds are incomplete for {table_key(table)}.{column['name']}; "
                    "propose a correction and obtain confirmation before generating DOCX."
                )

    # 2. Validate mapping structure & template content hash.
    if not isinstance(mapping, dict) or "operations" not in mapping:
        raise DocxBuildError("Invalid document mapping: expected object with 'operations' list.")
    template_sha_before = compute_file_sha256(tpl_path)
    expected_sha = mapping.get("template_content_sha256")
    if not expected_sha or expected_sha != template_sha_before:
        raise DocxBuildError(
            "Document mapping template_content_sha256 does not match the supplied template "
            f"(mapping={expected_sha!r}, actual={template_sha_before!r}). Re-inspect the template."
        )

    # 3. Inspect original template before copying for resolution & post-build verification.
    tpl_inspection = inspect_template(tpl_path)

    # 4. Copy the original template to output_path (never mutate source template).
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = _open_docx(tpl_path, label="Template")
    workspace_root = workspace_root or out_path.resolve().parent

    # Resolve ALL targets BEFORE mutating the XML tree so cloning never shifts indices.
    resolved_ops: list[tuple[dict[str, Any], Any]] = []
    for op_idx, op_spec in enumerate(mapping.get("operations", [])):
        op_name = op_spec.get("op")
        if not op_name:
            raise DocxBuildError(f"Operation at index {op_idx} is missing 'op'.")

        if op_name in {
            "set_paragraph_text",
            "replace_paragraph_token",
            "mark_erd_pending",
            "insert_erd_image",
        }:
            target = str(op_spec.get("target", ""))
            story, target = _story(doc, target)
            m = _PARA_REF_RE.match(target)
            if not m:
                raise DocxBuildError(f"Invalid paragraph ref '{target}' in operation {op_idx}.")
            p_idx = int(m.group(1))
            if p_idx >= len(story.paragraphs):
                raise DocxBuildError(f"Paragraph ref '{target}' out of range.")
            resolved_ops.append((op_spec, story.paragraphs[p_idx]))

        elif op_name == "set_table_cell":
            target = str(op_spec.get("target", ""))
            story, target = _story(doc, target)
            m = _CELL_REF_RE.match(target)
            if not m:
                raise DocxBuildError(f"Invalid cell ref '{target}' in operation {op_idx}.")
            t_idx, r_idx, c_idx = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if t_idx >= len(story.tables):
                raise DocxBuildError(f"Table ref 'tbl:{t_idx}' out of range.")
            tbl = story.tables[t_idx]
            if r_idx >= len(tbl.rows) or c_idx >= len(tbl.rows[r_idx].cells):
                raise DocxBuildError(f"Cell ref '{target}' out of range.")
            resolved_ops.append((op_spec, tbl.rows[r_idx].cells[c_idx]))

        elif op_name == "populate_table_rows":
            target = str(op_spec.get("target", ""))
            story, target = _story(doc, target)
            m = _TBL_REF_RE.match(target)
            if not m:
                raise DocxBuildError(f"Invalid table ref '{target}' in operation {op_idx}.")
            t_idx = int(m.group(1))
            if t_idx >= len(story.tables):
                raise DocxBuildError(f"Table ref '{target}' out of range.")
            resolved_ops.append((op_spec, story.tables[t_idx]))

        elif op_name in {"remove_paragraph", "remove_table_row"}:
            story, target = _story(doc, str(op_spec.get("target", "")))
            if op_name == "remove_paragraph":
                match = _PARA_REF_RE.fullmatch(target)
                if not match:
                    raise DocxBuildError(f"Invalid paragraph ref '{target}'.")
                resolved_ops.append((op_spec, story.paragraphs[int(match[1])]._p))
            else:
                match = re.fullmatch(r"tbl:(\d+):r(\d+)", target)
                if not match:
                    raise DocxBuildError(f"Invalid row ref '{target}'.")
                resolved_ops.append((op_spec, story.tables[int(match[1])].rows[int(match[2])]._tr))

        elif op_name == "repeat_block":
            block_spec = op_spec.get("block")
            if not isinstance(block_spec, dict):
                raise DocxBuildError(f"repeat_block at index {op_idx} requires 'block' definition.")
            block_els = _resolve_block_elements(doc, block_spec, tpl_inspection)
            resolved_ops.append((op_spec, block_els))

        else:
            raise DocxBuildError(f"Unsupported operation '{op_name}' at index {op_idx}.")

    # Initialize build/QA report.
    report = DocxQAReport(
        document_status="ready_for_review",
        passed=True,
        template_sha256_before=template_sha_before,
        template_sha256_after=template_sha_before,
        unresolved_mappings=list(mapping.get("unresolved_mappings") or []),
    )

    # 5. Execute all resolved operations deterministically.
    for op_spec, target_obj in resolved_ops:
        op_name = op_spec["op"]
        op_id = op_spec.get("id") or op_spec.get("target") or op_name

        if op_name in {
            "set_paragraph_text",
            "replace_paragraph_token",
            "mark_erd_pending",
            "insert_erd_image",
        }:
            _apply_paragraph_op(
                target_obj,
                op_spec,
                ir,
                doc=doc,
                workspace_root=workspace_root,
                report=report,
            )
            report.applied_operations += 1

        elif op_name == "set_table_cell":
            if "literal" in op_spec:
                val_str = _stringify_value(op_spec["literal"])
            else:
                found, raw_val = _resolve_path(ir, op_spec.get("source"))
                if found:
                    val_str = _stringify_value(raw_val)
                elif "default_if_missing" in op_spec:
                    val_str = _stringify_value(op_spec["default_if_missing"])
                else:
                    if op_spec.get("required"):
                        report.add_error(
                            "DOCX-MISSING-VALUE",
                            op_id,
                            f"Required source '{op_spec.get('source')}' is missing.",
                        )
                    val_str = "chưa cấp"
            _set_cell_text_preserving_format(
                target_obj,
                val_str,
                replace_token=op_spec.get("replace_token"),
            )
            report.applied_operations += 1

        elif op_name in {"remove_paragraph", "remove_table_row"}:
            if target_obj.tag == qn("w:p") and target_obj.find(f".//{qn('w:sectPr')}") is not None:
                raise DocxBuildError("Cannot remove a paragraph containing section geometry.")
            target_obj.getparent().remove(target_obj)
            report.applied_operations += 1

        elif op_name == "populate_table_rows":
            found, items = _resolve_path(ir, op_spec.get("source"))
            items_list = list(items) if found and isinstance(items, list) else []
            count = _populate_table_rows_on_table(
                target_obj,
                items_list,
                template_row_index=int(op_spec.get("template_row_index", 1)),
                columns_spec=op_spec.get("columns") or [],
                parent_item=ir,
                empty_behavior=str(op_spec.get("empty_behavior", "keep_empty_row")),
                empty_row_values=op_spec.get("empty_row_values"),
                preserve_existing_rows=bool(op_spec.get("preserve_existing_rows", False)),
                sample_row_end=op_spec.get("sample_row_end"),
            )
            report.repeated_block_counts[op_id] = count
            report.applied_operations += 1

        elif op_name == "repeat_block":
            found, items = _resolve_path(ir, op_spec.get("source"))
            items_list = list(items) if found and isinstance(items, list) else []
            proto_els: list[Any] = target_obj
            anchor_el = proto_els[0]
            body = doc.element.body
            item_ops = op_spec.get("item_operations") or []

            if not items_list:
                if op_spec.get("empty_behavior", "remove") == "remove":
                    for el in proto_els:
                        if el.getparent() is body:
                            body.remove(el)
                report.repeated_block_counts[op_id] = 0
                report.applied_operations += 1
                continue

            for item_idx, item in enumerate(items_list):
                cloned_els: list[Any] = []
                for proto in proto_els:
                    cloned = copy.deepcopy(proto)
                    _strip_bookmarks_in_element(cloned)
                    anchor_el.addprevious(cloned)
                    cloned_els.append(cloned)

                block_paras = [Paragraph(el, doc) for el in cloned_els if el.tag == qn("w:p")]
                block_tbls = [Table(el, doc) for el in cloned_els if el.tag == qn("w:tbl")]
                sub_cells = {}
                for sub_op in item_ops:
                    if sub_op.get("op") == "set_table_cell":
                        match = _CELL_REF_RE.fullmatch(str(sub_op.get("relative_ref", "")))
                        if not match:
                            raise DocxBuildError("Invalid relative cell reference.")
                        ti, ri, ci = map(int, match.groups())
                        sub_cells[id(sub_op)] = block_tbls[ti].rows[ri].cells[ci]

                for sub_op in item_ops:
                    sub_name = sub_op["op"]
                    rel_ref = str(sub_op.get("relative_ref", ""))
                    if sub_name in {
                        "set_paragraph_text",
                        "replace_paragraph_token",
                        "mark_erd_pending",
                        "insert_erd_image",
                    }:
                        m = _PARA_REF_RE.match(rel_ref)
                        if not m:
                            raise DocxBuildError(f"Invalid relative paragraph ref '{rel_ref}'.")
                        rp_idx = int(m.group(1))
                        if rp_idx >= len(block_paras):
                            raise DocxBuildError(
                                f"Relative paragraph ref '{rel_ref}' out of range "
                                f"(block has {len(block_paras)} paragraph(s))."
                            )
                        _apply_paragraph_op(
                            block_paras[rp_idx],
                            sub_op,
                            item,
                            doc=doc,
                            workspace_root=workspace_root,
                            parent_item=ir,
                            index0=item_idx,
                            report=report,
                        )
                    elif sub_name == "set_table_cell":
                        cell = sub_cells[id(sub_op)]
                        found, value = _resolve_path(
                            item, sub_op.get("source"), parent_item=ir, index0=item_idx
                        )
                        if "literal" in sub_op:
                            value = sub_op["literal"]
                        elif not found:
                            if sub_op.get("required"):
                                report.add_error("DOCX-MISSING-VALUE", op_id, rel_ref)
                            value = sub_op.get("default_if_missing", "chưa cấp")
                        _set_cell_text_preserving_format(
                            cell, _stringify_value(value), replace_token=sub_op.get("replace_token")
                        )
                    elif sub_name == "populate_table_rows":
                        m = _TBL_REF_RE.match(rel_ref)
                        if not m:
                            raise DocxBuildError(f"Invalid relative table ref '{rel_ref}'.")
                        rt_idx = int(m.group(1))
                        if rt_idx >= len(block_tbls):
                            raise DocxBuildError(
                                f"Relative table ref '{rel_ref}' out of range "
                                f"(block has {len(block_tbls)} table(s))."
                            )
                        sub_found, sub_items = _resolve_path(
                            item, sub_op.get("source"), parent_item=ir, index0=item_idx
                        )
                        sub_list = (
                            list(sub_items) if sub_found and isinstance(sub_items, list) else []
                        )
                        _populate_table_rows_on_table(
                            block_tbls[rt_idx],
                            sub_list,
                            template_row_index=int(sub_op.get("template_row_index", 1)),
                            columns_spec=sub_op.get("columns") or [],
                            parent_item=item,
                            empty_behavior=str(sub_op.get("empty_behavior", "keep_empty_row")),
                            empty_row_values=sub_op.get("empty_row_values"),
                            preserve_existing_rows=bool(
                                sub_op.get("preserve_existing_rows", False)
                            ),
                            sample_row_end=sub_op.get("sample_row_end"),
                        )
                    else:
                        raise DocxBuildError(f"Unsupported repeat_block sub-op '{sub_name}'.")

                if op_spec.get("source") == "tables" and isinstance(item, dict):
                    _mark_table_scope(doc, cloned_els, table_key(item))

            # Remove original prototype block elements after all clones are inserted.
            for el in proto_els:
                if el.getparent() is body:
                    body.remove(el)

            report.repeated_block_counts[op_id] = len(items_list)
            report.applied_operations += 1

    # Flag TOC/fields for refresh on open when the template contains Word fields.
    if tpl_inspection["fields"]:
        _enable_update_fields_on_open(doc)

    _unique_ooxml_ids(doc)
    # Save in the same directory and replace only after a complete ZIP is written.
    # Source read-only flags are never copied; failures leave an existing output intact.
    handle, temporary = tempfile.mkstemp(suffix=".docx", dir=out_path.parent)
    os.close(handle)
    try:
        doc.save(temporary)
        os.replace(temporary, out_path)
    finally:
        Path(temporary).unlink(missing_ok=True)

    # 6. Run deterministic Document QA on the saved output copy.
    return verify_docx(
        template_path=tpl_path,
        ir=ir,
        mapping=mapping,
        docx_path=out_path,
        prior_report=report,
        workspace_root=workspace_root,
        previous_docx_path=prev_path,
    )


# ---------------------------------------------------------------------------
# Deterministic Document QA (Separate from IR Structural QA)
# ---------------------------------------------------------------------------


def verify_docx(
    template_path: str | Path,
    ir: dict[str, Any],
    mapping: dict[str, Any],
    docx_path: str | Path,
    *,
    prior_report: DocxQAReport | None = None,
    workspace_root: Path | None = None,
    previous_docx_path: str | Path | None = None,
) -> DocxQAReport:
    """Run deterministic Document QA verifying readability, integrity, coverage, and structure."""
    tpl_path = _validate_docx_path(Path(template_path), label="Template")
    out_path = Path(docx_path)
    workspace_root = workspace_root or out_path.resolve().parent

    expected_sha = str(mapping.get("template_content_sha256") or "")
    actual_tpl_sha = compute_file_sha256(tpl_path)

    if prior_report is not None:
        report = prior_report
        report.template_sha256_after = actual_tpl_sha
    else:
        report = DocxQAReport(
            document_status="ready_for_review",
            passed=True,
            template_sha256_before=expected_sha or actual_tpl_sha,
            template_sha256_after=actual_tpl_sha,
            unresolved_mappings=list(mapping.get("unresolved_mappings") or []),
        )

    report.checked_artifacts = [
        "docx_readable",
        "template_integrity_sha256",
        "ir_to_docx_content",
        "repeating_block_counts",
        "section_geometry_and_headers_footers",
    ]
    report.not_checked = [
        "visual_layout_rendering (no DOCX-to-image renderer executed)",
        "word_pagination_and_toc_recalculation (python-docx does not recalculate Word fields)",
    ]

    # 1. Confirm source template remained unchanged.
    if expected_sha and actual_tpl_sha != expected_sha:
        report.add_error(
            "DOCX-TPL-MUTATED",
            tpl_path.name,
            "Source template SHA-256 differs from mapping template_content_sha256.",
        )

    # 2. Confirm output DOCX is readable.
    try:
        out_doc = _open_docx(out_path, label="Generated DOCX")
    except DocxBuildError as exc:
        report.add_error("DOCX-UNREADABLE", str(out_path), str(exc))
        report.document_status = "draft"
        return report

    ir_checks = evaluate_qa(
        ir,
        stage="delivery"
        if ir.get("erd_diagrams") and (mapping.get("erd_policy") or {}).get("required", True)
        else "design",
    )
    if not ir_checks.passed:
        report.errors.extend(ir_checks.errors)
        report.passed = False
        report.document_status = "draft"
        return report

    tpl_inspection = inspect_template(tpl_path)
    out_inspection = inspect_template(out_path)

    # 3. Verify section properties, page geometry, margins, headers & footers preserved.
    if tpl_inspection["summary"]["section_count"] != out_inspection["summary"]["section_count"]:
        report.add_error(
            "DOCX-SECTION-COUNT",
            "sections",
            f"Section count changed ({tpl_inspection['summary']['section_count']} -> "
            f"{out_inspection['summary']['section_count']}).",
        )
    else:
        for t_sec, o_sec in zip(
            tpl_inspection["sections"], out_inspection["sections"], strict=True
        ):
            for prop in (
                "orientation",
                "page_width_mm",
                "page_height_mm",
                "margins_mm",
                "different_first_page",
                "header_paragraph_count",
                "header_table_count",
                "footer_paragraph_count",
                "footer_table_count",
            ):
                if t_sec.get(prop) != o_sec.get(prop):
                    report.add_error(
                        "DOCX-SECTION-PROP",
                        f"section:{t_sec['index']}.{prop}",
                        f"Section property '{prop}' changed ({t_sec.get(prop)} -> "
                        f"{o_sec.get(prop)}).",
                    )

    # 4. Collect all generated text (paragraphs + table cells) for independent IR coverage checks.
    all_text_chunks: list[str] = [p.text for p in out_doc.paragraphs]
    for tbl in out_doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                all_text_chunks.append(cell.text)
    combined_text = "\n".join(all_text_chunks)
    full_text = "\n".join(n.text or "" for n in out_doc.element.body.iter(qn("w:t")))
    for part in out_doc.part.related_parts.values():
        if hasattr(part, "element") and part.content_type.endswith(("header+xml", "footer+xml")):
            full_text += "\n" + "\n".join(n.text or "" for n in part.element.iter(qn("w:t")))
    # Join split runs before looking for leftover template placeholders.
    for root in [
        out_doc.element,
        *[p.element for p in out_doc.part.related_parts.values() if hasattr(p, "element")],
    ]:
        for paragraph in root.iter(qn("w:p")):
            text = "".join(n.text or "" for n in paragraph.iter(qn("w:t")))
            if re.search(r"\{\{[^}]+\}\}", text):
                report.add_error("DOCX-PLACEHOLDER-REMAINS", "document", text)
            if re.search(r"(?i)bản nháp\s*[-–—]?\s*chưa phê duyệt", text):
                report.add_error("DOCX-STALE-APPROVAL-LABEL", "document", text)

    for element in out_doc.element.body.iter(qn("w:p")):
        paragraph_text = "".join(n.text or "" for n in element.iter(qn("w:t")))
        if re.search(r"(?im)^\s*(?:UNIQUE\s*\(|CHECK\s*\()", paragraph_text):
            report.add_error(
                "DOCX-RAW-CONSTRAINT-SQL",
                "document.body",
                "Raw UNIQUE/CHECK SQL is not permitted under table details; "
                "use field flags or business prose.",
            )

    # Check required IR content INDEPENDENTLY of mapping["operations"] so omitted mappings
    # cannot silently escape QA.
    for table in ir.get("tables", []):
        tkey = table_key(table)
        tname = table["name"]
        table_text, column_rows, table_prose = _table_document_scope(
            out_doc,
            tkey,
            tname,
            single_table=len(ir.get("tables", [])) == 1,
        )
        if not table_text:
            report.add_error(
                "DOCX-COVERAGE-SCOPE",
                tkey,
                "Cannot identify a dedicated table detail block for independent QA.",
            )
        flag_columns: dict[str, int] = {}
        columns_by_name = {c["name"]: c for c in table.get("columns", [])}
        for row in column_rows:
            headers = {cell.strip().lower(): index for index, cell in enumerate(row)}
            if ("nullable" in headers or "unique" in headers) and set(headers) & {
                "name",
                "column",
                "field",
                "tên cột",
                "tên trường",
                "type",
                "kiểu dữ liệu",
            }:
                flag_columns = {
                    key: headers[key] for key in ("nullable", "unique") if key in headers
                }
                continue
            column = next(
                (columns_by_name[value] for value in row if value in columns_by_name), None
            )
            if column is None:
                continue
            for flag, index in flag_columns.items():
                if index >= len(row):
                    continue
                expected = _resolve_derived(f"$derived.{flag}_flag", column, parent_item=table)
                if row[index] != expected:
                    report.add_error(
                        "DOCX-COLUMN-FLAG",
                        f"{tkey}.{column['name']}.{flag}",
                        f"Expected {expected!r}, found {row[index]!r}.",
                    )
        if not re.search(r"(?<!\w)" + re.escape(tname) + r"(?!\w)", table_text):
            report.add_error(
                "DOCX-MISSING-TABLE",
                tkey,
                f"Database table '{tname}' is not represented in generated DOCX.",
            )
        for col in table.get("columns", []):
            cname = col["name"]
            if "chưa cấp" in format_data_type(col):
                report.add_error(
                    "DOCX-TYPE-DESIGN-INCOMPLETE",
                    f"{tkey}.{cname}",
                    "Choose the final type/bounds with design rationale before document delivery.",
                )
            matching_rows = [row for row in column_rows if cname in row]
            if not matching_rows:
                report.add_error(
                    "DOCX-MISSING-COLUMN",
                    f"{tkey}.{cname}",
                    f"Column '{cname}' of table '{tname}' is not represented in generated DOCX.",
                )
            elif not any(format_data_type(col) in row for row in matching_rows):
                report.add_error(
                    "DOCX-COLUMN-TYPE",
                    f"{tkey}.{cname}",
                    "Column row does not contain the expected input SQL type/bounds.",
                )

        # Key evidence must be explicit; a plain column name is not a PK declaration.
        pk_summary = _format_pk_summary(table)
        pk_prose = any(
            line.strip() == pk_summary
            or re.search(
                r"(?i)(?:\bPK|khóa chính).*?:\s*" + re.escape(pk_summary) + r"(?!\w)", line
            )
            for line in table_prose
        ) or any(pk_summary in row and any("PK" in cell for cell in row) for row in column_rows)
        for pk_col in _table_pk_columns(table):
            pk_flag = any(
                pk_col in row and any(re.search(r"\bPK\b", cell) for cell in row)
                for row in column_rows
            )
            if not (pk_prose or pk_flag):
                report.add_error(
                    "DOCX-MISSING-PK",
                    f"{tkey}.{pk_col}",
                    f"Primary key column '{pk_col}' of '{tname}' is missing in generated DOCX.",
                )

        # Declared FKs (single and composite)
        for fk in extract_table_foreign_keys(table):
            expected_mappings = [
                f"{src} -> {fk['ref_table']}.{ref}"
                for src, ref in zip(fk["columns"], fk["ref_columns"], strict=True)
            ]
            if not all(value in table_text for value in expected_mappings):
                report.add_error(
                    "DOCX-MISSING-FK",
                    f"{tkey}->{fk['ref_table']}",
                    f"Foreign key target '{fk['ref_table']}' for '{tname}' is missing in DOCX.",
                )

        # Declared unique constraints
        for uc in (table.get("constraints") or {}).get("unique_constraints") or []:
            uc_cols = uc.get("columns") or []
            uc_name = uc.get("name")
            if uc_name and uc_name in table_text:
                continue
            if uc_cols and set(uc_cols) == set(_table_pk_columns(table)):
                continue
            if len(uc_cols) == 1 and any(uc_cols[0] in row and "X" in row for row in column_rows):
                continue
            if f"Duy nhất: {', '.join(uc_cols)}" in table_text:
                continue
            report.add_error(
                "DOCX-MISSING-UNIQUE",
                f"{tkey}.{uc_name or uc_cols}",
                f"Unique constraint {uc_name or uc_cols} on '{tname}' is missing in DOCX.",
            )

        # Machine SQL remains in the IR. Verify the business description instead
        # of forcing raw CHECK expressions into the Word body to satisfy coverage.
        for chk in (table.get("constraints") or {}).get("check_constraints") or []:
            expr = chk.get("expression", "")
            chk_name = chk.get("name")
            description = chk.get("description")
            if not description:
                marker = f"check_business_description ({tkey}.{chk_name or expr})"
                report.not_checked.append(marker)
                continue
            if description in table_text:
                continue
            report.add_error(
                "DOCX-MISSING-CHECK",
                f"{tkey}.{chk_name or expr}",
                f"Business description of check constraint on '{tname}' is missing in DOCX.",
            )

        # Declared indexes
        for idx in table.get("indexes") or []:
            idx_name = idx["name"]
            omitted = any(
                not u.get("required", True)
                and u.get("ir_path") in {"tables[*].indexes", f"tables.{tkey}.indexes"}
                for u in mapping.get("unresolved_mappings", [])
            )
            if omitted:
                continue
            if idx_name not in table_text:
                report.add_error(
                    "DOCX-MISSING-INDEX",
                    f"{tkey}.{idx_name}",
                    f"Index '{idx_name}' on '{tname}' is not represented in generated DOCX.",
                )

        # Declared physical partitions
        part = table.get("partition")
        partition_omitted = any(
            not u.get("required", True)
            and u.get("ir_path") in {"tables[*].partition", f"tables.{tkey}.partition"}
            for u in mapping.get("unresolved_mappings", [])
        )
        if isinstance(part, dict) and not partition_omitted:
            strategy = part.get("strategy")
            part_keys = part.get("key_columns") or []
            if strategy and strategy != "unknown" and strategy not in table_text:
                report.add_error(
                    "DOCX-MISSING-PARTITION",
                    tkey,
                    f"Partition strategy '{strategy}' on '{tname}' is not represented in DOCX.",
                )
            for pcol in part_keys:
                if pcol not in table_text:
                    report.add_error(
                        "DOCX-MISSING-PARTITION",
                        f"{tkey}.{pcol}",
                        f"Partition key '{pcol}' on '{tname}' is not represented in DOCX.",
                    )

    # Verify core styles from the template are still present in the generated document.
    missing_styles = [
        style_name
        for style_name in tpl_inspection["styles_used"]
        if style_name not in out_inspection["styles_used"]
    ]
    if missing_styles:
        report.add_warning(
            "DOCX-STYLE-CHANGED",
            "styles",
            f"Some template styles no longer appear in output paragraphs/tables: {missing_styles}.",
        )

    # 5. Verify original template artwork preservation & per-block ERD embedding.
    tpl_doc = _open_docx(tpl_path, label="Template")
    tpl_drawings, tpl_img_hashes = _collect_embedded_image_hashes(tpl_doc)
    out_drawings, out_img_hashes = _collect_embedded_image_hashes(out_doc)
    replaced_drawings, replaced_images = _replaced_artwork(tpl_doc, mapping)
    required_images = _image_inventory(tpl_doc.element.body, tpl_doc.part) - replaced_images
    output_images = _image_inventory(out_doc.element.body, out_doc.part)
    for orig_hash, count in required_images.items():
        if output_images[orig_hash] < count:
            report.add_error(
                "DOCX-TPL-IMAGE-LOST",
                tpl_path.name,
                "An original template image (e.g., cover artwork) is missing from generated DOCX.",
            )

    # 6. Verify expected repeated block counts when recorded during build.
    for op_spec in mapping.get("operations", []):
        op_id = op_spec.get("id") or op_spec.get("target") or op_spec.get("op")
        if op_spec.get("op") in {"repeat_block", "populate_table_rows"}:
            found, items = _resolve_path(ir, op_spec.get("source"))
            expected_count = len(items) if found and isinstance(items, list) else 0
            if op_id in report.repeated_block_counts:
                actual_count = report.repeated_block_counts[op_id]
                if actual_count != expected_count:
                    report.add_error(
                        "DOCX-REPEAT-COUNT",
                        str(op_id),
                        f"Expected {expected_count} repeated item(s), got {actual_count}.",
                    )

    # 7. Check unresolved mappings (required unresolved mappings are blocking errors).
    has_required_unresolved = False
    for unres in report.unresolved_mappings:
        target_path = str(unres.get("ir_path") or "unknown")
        reason = str(unres.get("reason") or "No compatible template location.")
        if unres.get("required"):
            has_required_unresolved = True
            report.add_error(
                "DOCX-UNRESOLVED-REQUIRED",
                target_path,
                f"Required IR content has no compatible template mapping: {reason}",
            )
        else:
            report.add_warning(
                "DOCX-UNRESOLVED-OPTIONAL",
                target_path,
                f"Optional IR content not mapped to template: {reason}",
            )

    # 8. ERD embedding, coverage & semantic review gates (Sections 9 & 11).
    erd_policy = mapping.get("erd_policy") or {}
    erd_required = bool(erd_policy.get("required", True))
    erd_status = erd_policy.get("status")
    semantic_review_done = bool(erd_policy.get("semantic_review_completed", False))
    erds_in_ir = list(ir.get("erd_diagrams") or [])
    if erd_required and erds_in_ir:
        artifacts = evaluate_erd_artifacts(
            ir, workspace_root=workspace_root or out_path.resolve().parent
        )
        report.errors.extend(artifacts.errors)
        report.warnings.extend(artifacts.warnings)
        report.passed = report.passed and artifacts.passed
    erds_verified_embedded = False

    if erd_required:
        if erd_status == "pending" or not erds_in_ir:
            report.not_checked.append("rendered_erd_images (pending)")
            report.add_warning(
                "DOCX-ERD-PENDING",
                "erd_diagrams",
                "Required ERD images are not yet available; document is classified as Draft.",
            )
        else:
            report.checked_artifacts.append("embedded_erd_images")
            ir_delivery_qa = evaluate_qa(ir, stage="delivery")
            for ir_err in ir_delivery_qa.errors:
                report.add_error(
                    "DOCX-IR-DELIVERY-QA",
                    ir_err.target,
                    f"IR delivery-stage QA error: [{ir_err.code}] {ir_err.message}",
                )

            missing_erd_embeds = 0
            expected_embed_count = 0
            for erd in erds_in_ir:
                erd_id = str(erd.get("id") or "<unknown>")
                img_raw = erd.get("image_path")
                if not img_raw:
                    missing_erd_embeds += 1
                    report.add_error(
                        "DOCX-ERD-NOT-EMBEDDED",
                        f"erd.{erd_id}",
                        f"ERD '{erd_id}' has no image_path to embed.",
                    )
                    continue
                img_path = resolve_workspace_path(img_raw, workspace_root)
                if not is_safe_workspace_path(img_path, workspace_root) or not img_path.is_file():
                    missing_erd_embeds += 1
                    report.add_error(
                        "DOCX-ERD-NOT-EMBEDDED",
                        f"erd.{erd_id}",
                        f"ERD '{erd_id}' image file '{img_raw}' is missing or outside workspace.",
                    )
                    continue
                expected_embed_count += 1
                expected_img_hash = compute_file_sha256(img_path)
                if expected_img_hash not in out_img_hashes:
                    missing_erd_embeds += 1
                    report.add_error(
                        "DOCX-ERD-NOT-EMBEDDED",
                        f"erd.{erd_id}",
                        f"ERD '{erd_id}' PNG '{img_path.name}' was not embedded in DOCX.",
                    )

            for blk in report.embedded_erd_blocks:
                if not blk.get("has_drawing_in_block"):
                    missing_erd_embeds += 1
                    report.add_error(
                        "DOCX-ERD-BLOCK-MISSING-DRAWING",
                        blk["erd_id"],
                        f"Mapped ERD block for '{blk['erd_id']}' contains no drawing element.",
                    )

            if out_drawings != tpl_drawings - replaced_drawings + expected_embed_count:
                missing_erd_embeds += 1
                report.add_error(
                    "DOCX-ERD-DRAWING-COUNT",
                    "erd_diagrams",
                    f"Expected {tpl_drawings - replaced_drawings + expected_embed_count} drawings "
                    f"(template={tpl_drawings} + ERDs={expected_embed_count}), "
                    f"found {out_drawings}.",
                )

            erds_verified_embedded = missing_erd_embeds == 0 and expected_embed_count > 0
            if not semantic_review_done:
                report.not_checked.append("erd_semantic_and_visual_review (not confirmed)")
                report.add_warning(
                    "DOCX-ERD-REVIEW-PENDING",
                    "erd_diagrams",
                    "ERD semantic and visual review not marked completed; keeping Draft status.",
                )
            else:
                report.checked_artifacts.append("erd_semantic_review_recorded")

    # 9. Check DBMS confirmation, blocking IR findings, and Update Mode safeguards.
    dbms_unknown = not ir.get("target_dbms") or ir.get("target_dbms") == "unknown"
    if dbms_unknown:
        report.add_warning(
            "DOCX-DBMS-UNKNOWN",
            "ir.target_dbms",
            "Target DBMS is unknown; generated DOCX is classified as Draft.",
        )

    blocking_ir_findings = [
        f
        for f in ir.get("findings") or []
        if f.get("severity") == "error"
        or (f.get("category") == "breaking_change" and f.get("needs_confirmation", True))
    ]
    if blocking_ir_findings:
        report.add_warning(
            "DOCX-BLOCKING-FINDINGS",
            "ir.findings",
            f"{len(blocking_ir_findings)} blocking Design IR finding(s) remain unresolved.",
        )

    update_ctx = mapping.get("update_context") or {}
    update_blocks_ready = False
    prev_raw = previous_docx_path or update_ctx.get("previous_docx_path")
    if prev_raw:
        prev_p = Path(str(prev_raw))
        expected_prev_sha = update_ctx.get("previous_docx_sha256")
        if prev_p.is_file():
            try:
                _validate_update_confirmation(ir, mapping, prev_p)
            except DocxBuildError as exc:
                report.add_error("DOCX-UPDATE-CONFIRMATION", "update_context", str(exc))
            if compute_file_sha256(prev_p) == compute_file_sha256(tpl_path):
                _verify_untouched_content(_open_docx(prev_p), out_doc, mapping, report)
                report.checked_artifacts.append("untouched_previous_content")
            else:
                report.add_error(
                    "DOCX-UPDATE-BASE",
                    "previous_docx",
                    "Mapping must target the previous DOCX to preserve manual content.",
                )
            actual_prev_sha = compute_file_sha256(prev_p)
            report.checked_artifacts.append("previous_docx_integrity_sha256")
            if expected_prev_sha and actual_prev_sha != expected_prev_sha:
                report.add_error(
                    "DOCX-PREV-MUTATED",
                    prev_p.name,
                    "Previous TKCSDL DOCX SHA-256 changed; source document must stay untouched.",
                )
            prev_insp = inspect_template(prev_p)
            if prev_insp.get("unsupported_features"):
                update_blocks_ready = True
                report.add_warning(
                    "DOCX-UNSUPPORTED-FEATURES",
                    prev_p.name,
                    f"Previous DOCX contains unsupported Word features that may not transfer: "
                    f"{prev_insp['unsupported_features']}.",
                )

    manual_snippets = list(update_ctx.get("preserved_manual_snippets") or [])
    if manual_snippets:
        report.checked_artifacts.append("manual_content_preservation")
        for snippet in manual_snippets:
            if str(snippet) not in combined_text:
                report.add_error(
                    "DOCX-MANUAL-CONTENT-LOST",
                    "manual_content",
                    f"Expected preserved manual content snippet is missing: {snippet!r}.",
                )

    expected_revs = list(update_ctx.get("expected_revision_versions") or [])
    if expected_revs:
        report.checked_artifacts.append("revision_history_versions")
        for rev_ver in expected_revs:
            if str(rev_ver) not in combined_text:
                report.add_error(
                    "DOCX-REVISION-MISSING",
                    f"revision.{rev_ver}",
                    f"Expected revision history version '{rev_ver}' not found in generated DOCX.",
                )

    if update_ctx.get("baseline_complete") is False:
        update_blocks_ready = True
        report.add_warning(
            "DOCX-BASELINE-INCOMPLETE",
            "update_context.baseline_complete",
            "Baseline reconstruction is incomplete; document must remain Draft.",
        )

    ir_diff_unresolved = list((ir.get("diff") or {}).get("unresolved_changes") or [])
    ctx_unresolved_dest = list(update_ctx.get("unresolved_destructive_changes") or [])
    if ir_diff_unresolved or ctx_unresolved_dest:
        update_blocks_ready = True
        report.add_warning(
            "DOCX-UPDATE-UNRESOLVED",
            "diff.unresolved_changes",
            f"{len(ir_diff_unresolved) + len(ctx_unresolved_dest)} unresolved update/destructive "
            "change(s) remain; document must remain Draft.",
        )

    # Destructive changes cannot be authorized solely by an AI-set confirmation flag;
    # require explicit external approval metadata (`approved_by` or `approval_reference`).
    unapproved_destructive = [
        c
        for c in (ir.get("diff") or {}).get("changes") or []
        if (
            c.get("destructive") is True
            or str(c.get("category", "")).endswith("_removed_candidate")
        )
        and not (c.get("approved_by") or c.get("approval_reference"))
    ]
    if unapproved_destructive:
        update_blocks_ready = True
        report.add_error(
            "DOCX-UNAPPROVED-DESTRUCTIVE",
            "diff.changes",
            f"{len(unapproved_destructive)} destructive change(s) lack explicit external "
            "approval evidence ('approved_by' or 'approval_reference'); refusing ready_for_review.",
        )

    review = mapping.get("document_review") or {}
    signoff_review_done = not prev_raw or review.get("previous_approvals_cleared") is True
    if not signoff_review_done:
        report.add_warning(
            "DOCX-PRIOR-APPROVAL-REVIEW",
            "document_review",
            "Review and clear prior sign-off before marking an update ready.",
        )
    design_review = mapping.get("design_review") or {}
    design_review_done = design_review.get("completed") is True and design_review.get(
        "reviewed_ir_sha256"
    ) == compute_content_hash(ir)
    if not design_review_done:
        report.not_checked.append("semantic_design_review")
        report.add_warning(
            "DOCX-DESIGN-REVIEW-PENDING",
            "design_review",
            "Semantic design review must cover this exact proposed IR.",
        )
    page_count = review.get("page_count")
    visual_review_done = (
        review.get("completed") is True
        and bool(review.get("renderer"))
        and isinstance(page_count, int)
        and page_count > 0
        and review.get("rendered_docx_sha256") == compute_file_sha256(out_path)
        and set(review.get("reviewed_pages") or []) == set(range(1, page_count + 1))
    )
    if visual_review_done:
        report.checked_artifacts.append("rendered_docx_all_pages_review_recorded")
        report.not_checked = [item for item in report.not_checked if "visual" not in item]
    else:
        report.add_warning(
            "DOCX-VISUAL-REVIEW-PENDING",
            "document_review",
            "Render and inspect every page of this exact DOCX before ready_for_review.",
        )
        report.not_checked.append("rendered_docx_all_pages")

    # Delivery gate: ready_for_review ONLY when all gates pass.
    is_draft = (
        not report.passed
        or has_required_unresolved
        or dbms_unknown
        or len(blocking_ir_findings) > 0
        or update_blocks_ready
        or not visual_review_done
        or not design_review_done
        or not signoff_review_done
        or not erd_required
        or (erd_required and (not erds_verified_embedded or not semantic_review_done))
    )
    report.document_status = "draft" if is_draft else "ready_for_review"
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect an internal DOCX template, populate a copy from Design IR, or verify."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_inspect = subparsers.add_parser(
        "inspect",
        help="Inspect an internal DOCX template into a lightweight JSON structure.",
    )
    p_inspect.add_argument("--template", required=True, type=Path, help="Internal template .docx")
    p_inspect.add_argument("--output", required=True, type=Path, help="Output inspection JSON")

    p_build = subparsers.add_parser(
        "build",
        help="Populate a copy of the internal DOCX template using Design IR and AI mapping.",
    )
    p_build.add_argument("--template", required=True, type=Path, help="Internal template .docx")
    p_build.add_argument("--ir", required=True, type=Path, help="Validated Design IR JSON")
    p_build.add_argument(
        "--mapping", required=True, type=Path, help="Runtime document mapping JSON"
    )
    p_build.add_argument("--output", required=True, type=Path, help="Output .docx path (new copy)")
    p_build.add_argument(
        "--workspace-root",
        type=Path,
        default=None,
        help="Optional workspace directory boundary for validating embedded ERD image paths",
    )
    p_build.add_argument(
        "--previous-docx",
        type=Path,
        default=None,
        help="Optional previous TKCSDL .docx (Update Mode overwrite & integrity safeguard)",
    )
    p_build.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional output path for the JSON build & Document QA report",
    )

    p_verify = subparsers.add_parser(
        "verify",
        help="Run deterministic Document QA against an already generated DOCX.",
    )
    p_verify.add_argument("--template", required=True, type=Path, help="Original template .docx")
    p_verify.add_argument("--ir", required=True, type=Path, help="Design IR JSON")
    p_verify.add_argument("--mapping", required=True, type=Path, help="Document mapping JSON")
    p_verify.add_argument("--docx", required=True, type=Path, help="Generated .docx to verify")
    p_verify.add_argument(
        "--workspace-root",
        type=Path,
        default=None,
        help="Optional workspace directory boundary for verifying ERD image paths",
    )
    p_verify.add_argument(
        "--previous-docx",
        type=Path,
        default=None,
        help="Optional previous TKCSDL .docx for Update Mode integrity verification",
    )
    p_verify.add_argument("--json", action="store_true", dest="as_json", help="Print JSON report")

    args = parser.parse_args()

    try:
        if args.command == "inspect":
            structure = inspect_template(args.template)
            out_path = save_json(structure, args.output)
            s = structure["summary"]
            print(
                f"Inspected '{structure['source']['file']}' "
                f"({s['section_count']} section(s), {s['paragraph_count']} paragraph(s), "
                f"{s['table_count']} table(s), {s['bookmark_count']} bookmark(s)) -> {out_path}"
            )
            return

        if args.command == "build":
            ir = load_json(args.ir)
            mapping = load_json(args.mapping)
            report = build_docx(
                ir,
                args.template,
                mapping,
                args.output,
                workspace_root=args.workspace_root,
                previous_docx_path=args.previous_docx,
            )
            if args.report is not None:
                save_json(report.to_dict(), args.report)
            print(
                f"Built '{args.output}' (status={report.document_status}, "
                f"applied={report.applied_operations}, "
                f"errors={len(report.errors)}, warnings={len(report.warnings)})"
            )
            print(f"Checked: {', '.join(report.checked_artifacts)}")
            print(f"Not checked: {', '.join(report.not_checked)}")
            for warn in report.warnings:
                print(warn.format_line(), file=sys.stderr)
            for err in report.errors:
                print(err.format_line(), file=sys.stderr)
            if not report.passed:
                sys.exit(1)
            return

        if args.command == "verify":
            ir = load_json(args.ir)
            mapping = load_json(args.mapping)
            report = verify_docx(
                args.template,
                ir,
                mapping,
                args.docx,
                workspace_root=args.workspace_root,
                previous_docx_path=args.previous_docx,
            )
            if args.as_json:
                print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(
                    f"Document QA status={report.document_status}, passed={report.passed} "
                    f"(errors={len(report.errors)}, warnings={len(report.warnings)})"
                )
                print(f"Checked: {', '.join(report.checked_artifacts)}")
                print(f"Not checked: {', '.join(report.not_checked)}")
                for warn in report.warnings:
                    print(warn.format_line(), file=sys.stderr)
                for err in report.errors:
                    print(err.format_line(), file=sys.stderr)
            if not report.passed:
                sys.exit(1)

    except (DocxBuildError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(
            json.dumps({"error": "DOCX-INPUT", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
