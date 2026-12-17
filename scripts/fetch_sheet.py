"""Google Sheets input snapshot & 3-way revision reconciliation helper.

Supports Viewer-only Google Sheets links cleanly without fabricating Google Drive
Version History metadata:
  - Parses Google Sheets URLs and downloads/ingests an .xlsx snapshot.
  - Extracts any in-sheet Revision Log / changelog tables with source coordinates.
  - Optionally ingests Google Drive API revisions JSON when Editor access exists.
  - Reconciles 3 sources before updating DOCX Bảng Ghi Nhận Thay Đổi:
      (1) Sheet Revision Log (and Drive revisions if available),
      (2) Previous DOCX revision history rows,
      (3) Structural schema diff from scripts/diff_ir.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    _skill_root = str(Path(__file__).resolve().parent.parent)
    if sys.path[:1] != [_skill_root]:
        sys.path.insert(0, _skill_root)

from scripts.ir_utils import build_revision_entry, load_json, save_json  # noqa: E402
from scripts.parse_input import extract_workbook  # noqa: E402

_SHEET_ID_RE = re.compile(
    r"https?://docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]{10,})"
)

_VIEWER_LIMITATION = (
    "Google Drive Version History API (revisions.list) requires Editor access and is "
    "unavailable under Viewer-only permission; reconciliation uses the Tổng quan / "
    "Revision Log tab (strictly read-only, never editing the source Sheet), snapshot "
    "SHA-256, previous DOCX changelog, and structural IR diff."
)

# Header keyword buckets used only to locate candidate revision tables inside a workbook.
_HEADER_KEYWORDS: dict[str, tuple[str, ...]] = {
    "version": (
        "phiên bản",
        "phien ban",
        "version",
        "ver",
        "v.",
        "mã phiên bản",
    ),
    "date": (
        "ngày",
        "ngay",
        "date",
        "thời gian",
        "thoi gian",
        "updated",
        "created",
    ),
    "description": (
        "nội dung",
        "noi dung",
        "mô tả",
        "mo ta",
        "thay đổi",
        "thay doi",
        "description",
        "changes",
        "change",
        "ghi chú",
        "ghi chu",
        "chi tiết",
        "chi tiet",
    ),
    "author": (
        "người sửa",
        "nguoi sua",
        "người thực hiện",
        "nguoi thuc hien",
        "người tạo",
        "nguoi tao",
        "tác giả",
        "tac gia",
        "author",
        "editor",
        "by",
    ),
    "change_type": (
        "loại",
        "loai",
        "type",
        "a/m/d",
        "hành động",
        "hanh dong",
    ),
    "location": (
        "vị trí",
        "vi tri",
        "mục",
        "muc",
        "sheet",
        "bảng",
        "bang",
        "location",
        "scope",
    ),
}

_REVISION_SHEET_HINTS = (
    "lịch sử",
    "lich su",
    "history",
    "revision",
    "changelog",
    "change log",
    "thay đổi",
    "thay doi",
    "tổng quan",
    "tong quan",
    "overview",
    "cover",
    "bìa",
    "bia",
)


def parse_google_sheet_url(url: str) -> dict[str, Any]:
    """Extract Google Sheets file_id, optional gid, and standard XLSX export URL."""
    cleaned = url.strip()
    match = _SHEET_ID_RE.search(cleaned)
    if not match:
        raise ValueError(
            "Not a recognized Google Sheets URL "
            f"(expected https://docs.google.com/spreadsheets/d/<id>/...): {url!r}"
        )
    file_id = match.group(1)
    parsed = urllib.parse.urlparse(cleaned)
    qs = urllib.parse.parse_qs(parsed.query)
    gid = qs.get("gid", [None])[0]
    if gid is None and parsed.fragment:
        frag_qs = urllib.parse.parse_qs(parsed.fragment)
        gid = frag_qs.get("gid", [None])[0]
    export_url = f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=xlsx"
    return {
        "url": cleaned,
        "file_id": file_id,
        "gid": gid,
        "export_xlsx_url": export_url,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_sheet_xlsx(url: str, dest_path: Path, *, timeout: int = 30) -> dict[str, Any]:
    """Download a Google Sheet as .xlsx via the public/link-shared export endpoint.

    Returns a status dict. Never raises on HTTP auth redirects—returns actionable
    guidance so callers can export via an authenticated plugin/browser and pass --snapshot.
    """
    info = parse_google_sheet_url(url)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(
        info["export_xlsx_url"],
        headers={"User-Agent": "database-design-skill/1.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            data = resp.read()
            content_type = (resp.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as exc:
        return {
            "downloaded": False,
            "error": f"HTTP {exc.code}: {exc.reason}",
            "guidance": (
                "Sheet link requires Google authentication or restricted access. "
                "Export the spreadsheet as .xlsx using the gdrive/gsheets plugin or browser "
                "and re-run fetch_sheet.py with --snapshot <exported.xlsx>."
            ),
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "downloaded": False,
            "error": str(exc),
            "guidance": (
                "Network download unavailable. Export the spreadsheet as .xlsx locally or via "
                "the gdrive/gsheets plugin and pass --snapshot <exported.xlsx>."
            ),
        }

    # Verify ZIP/XLSX magic header (PK\x03\x04); Google returns HTML login page when auth is needed.
    if not data.startswith(b"PK\x03\x04") or "text/html" in content_type:
        return {
            "downloaded": False,
            "error": "Export endpoint returned non-XLSX content (likely a Google sign-in page).",
            "guidance": (
                "This Google Sheet is not anonymously downloadable. Export it as .xlsx "
                "using the authenticated gdrive/gsheets plugin or browser, then pass "
                "--snapshot <file.xlsx>."
            ),
        }

    dest_path.write_bytes(data)
    return {
        "downloaded": True,
        "snapshot_path": str(dest_path),
        "content_sha256": _sha256_file(dest_path),
        "file_size_bytes": len(data),
    }


def _cell_text(cell: dict[str, Any]) -> str:
    val = cell.get("cached_value") if cell.get("value_type") == "formula" else cell.get("value")
    if val is None:
        return ""
    return " ".join(str(val).strip().split())


def _match_header_role(text: str) -> str | None:
    norm = text.strip().lower()
    if not norm or len(norm) > 60:
        return None
    for role, keywords in _HEADER_KEYWORDS.items():
        if any(kw in norm for kw in keywords):
            return role
    return None


def extract_in_sheet_revisions(raw_input: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract candidate revision/changelog entries from any worksheet in Raw Input JSON.

    Every extracted row preserves exact sheet name and row number for traceability.
    """
    entries: list[dict[str, Any]] = []
    for sheet in raw_input.get("sheets") or []:
        sheet_name = str(sheet.get("name") or "")
        rows = sheet.get("rows") or []
        if not rows:
            continue

        sheet_hint_match = any(h in sheet_name.lower() for h in _REVISION_SHEET_HINTS)

        idx = 0
        while idx < len(rows):
            row_obj = rows[idx]
            cells = row_obj.get("cells") or []
            col_roles: dict[int, str] = {}
            for cell in cells:
                text = _cell_text(cell)
                role = _match_header_role(text)
                if role and role not in col_roles.values():
                    col_roles[int(cell["col"])] = role

            roles_found = set(col_roles.values())
            # Require at least 2 distinct changelog columns including (version or date) and
            # description, or (version + date) on a sheet hinting at overview/history.
            is_header = (
                len(roles_found) >= 3
                and bool(roles_found & {"version", "date"})
                and "description" in roles_found
            ) or (
                sheet_hint_match
                and len(roles_found) >= 2
                and bool(roles_found & {"version", "date"})
                and bool(roles_found & {"description", "version", "date"})
            )
            if not is_header:
                idx += 1
                continue

            header_row_num = int(row_obj["row"])
            min_col = min(col_roles)
            max_col = max(col_roles)
            idx += 1
            empty_gap = 0
            last_row_num = header_row_num

            while idx < len(rows):
                data_row = rows[idx]
                row_num = int(data_row["row"])
                if row_num - last_row_num > 2:
                    break
                row_cells = {
                    int(c["col"]): _cell_text(c)
                    for c in (data_row.get("cells") or [])
                    if min_col <= int(c["col"]) <= max_col
                }
                if not any(row_cells.values()):
                    empty_gap += 1
                    if empty_gap >= 1:
                        break
                    idx += 1
                    continue

                # Stop if we hit another section header row.
                next_roles = {
                    _match_header_role(txt) for txt in row_cells.values() if _match_header_role(txt)
                }
                if len(next_roles) >= 3 and all(
                    _match_header_role(row_cells.get(c, "")) == r for c, r in col_roles.items()
                ):
                    break

                entry: dict[str, Any] = {
                    "sheet": sheet_name,
                    "row": row_num,
                    "source_type": "sheet_tab",
                }
                for col_idx, role in col_roles.items():
                    val = row_cells.get(col_idx, "")
                    if val:
                        entry[role] = val

                # Skip placeholder/blank numbered rows without meaningful version/date/description.
                if any(entry.get(k) for k in ("version", "date", "description")):
                    entries.append(entry)
                last_row_num = row_num
                idx += 1
    return entries


def _norm_token(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def reconcile_revisions(
    *,
    sheet_revisions: list[dict[str, Any]],
    prev_docx_revisions: list[dict[str, Any]] | None = None,
    diff_report: dict[str, Any] | None = None,
    source_sheet: dict[str, Any] | None = None,
    prev_source_sheet: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Perform 3-way reconciliation across Sheet log, previous DOCX log, and IR diff."""
    prev_docx_revisions = prev_docx_revisions or []
    source_sheet = source_sheet or {}
    diff_changes = list((diff_report or {}).get("changes") or [])

    access_level = str(source_sheet.get("access_level") or "viewer").lower()
    limitations: list[str] = list(source_sheet.get("limitations") or [])
    if access_level != "editor" and _VIEWER_LIMITATION not in limitations:
        limitations.append(_VIEWER_LIMITATION)

    snapshot_changed: bool | None = None
    if prev_source_sheet and prev_source_sheet.get("content_sha256") and source_sheet.get(
        "content_sha256"
    ):
        snapshot_changed = (
            prev_source_sheet["content_sha256"] != source_sheet["content_sha256"]
        )

    docx_versions = {
        _norm_token(r.get("new_version"))
        for r in prev_docx_revisions
        if _norm_token(r.get("new_version")) not in {"", "n/a", "chưa cấp"}
    }
    docx_dates_descs = {
        (_norm_token(r.get("change_date")), _norm_token(r.get("change_desc")))
        for r in prev_docx_revisions
    }

    matched_entries: list[dict[str, Any]] = []
    sheet_entries_not_in_docx: list[dict[str, Any]] = []
    for entry in sheet_revisions:
        ver = _norm_token(entry.get("version"))
        date_val = _norm_token(entry.get("date"))
        desc_val = _norm_token(entry.get("description"))
        is_matched = (ver and ver in docx_versions) or (
            (date_val, desc_val) in docx_dates_descs and bool(desc_val)
        )
        if is_matched:
            matched_entries.append(entry)
        else:
            sheet_entries_not_in_docx.append(entry)

    sheet_versions = {
        _norm_token(e.get("version"))
        for e in sheet_revisions
        if _norm_token(e.get("version")) not in {"", "n/a"}
    }
    docx_versions_not_in_sheet = [
        r
        for r in prev_docx_revisions
        if _norm_token(r.get("new_version")) not in {"", "n/a", "chưa cấp"}
        and _norm_token(r.get("new_version")) not in sheet_versions
    ]

    discrepancies: list[dict[str, Any]] = []
    if diff_changes and not sheet_entries_not_in_docx:
        discrepancies.append(
            {
                "code": "REV-SCHEMA-CHANGED-NO-SHEET-LOG",
                "severity": "warning",
                "message": (
                    f"Structural diff detected {len(diff_changes)} schema change(s), "
                    "but no new matching revision row was found in the Sheet's Tổng quan / "
                    "Revision Log. Report this to the user without modifying the source Sheet."
                ),
            }
        )
    if sheet_entries_not_in_docx and diff_report is not None and not diff_changes:
        discrepancies.append(
            {
                "code": "REV-SHEET-LOG-NO-SCHEMA-CHANGE",
                "severity": "warning",
                "message": (
                    f"Found {len(sheet_entries_not_in_docx)} revision row(s) on the Sheet not "
                    "present in the previous DOCX, but structural IR diff reported 0 changes."
                ),
            }
        )
    if len(sheet_entries_not_in_docx) > 1:
        discrepancies.append(
            {
                "code": "REV-MULTIPLE-UNSYNCED-SHEET-VERSIONS",
                "severity": "info",
                "message": (
                    f"Sheet contains {len(sheet_entries_not_in_docx)} revision entries not yet "
                    "recorded in the previous DOCX; append one corresponding row per entry to "
                    "Bảng Ghi Nhận Thay Đổi (never modify the source Sheet)."
                ),
            }
        )
    if docx_versions_not_in_sheet and sheet_revisions:
        discrepancies.append(
            {
                "code": "REV-DOCX-VERSION-NOT-IN-SHEET",
                "severity": "info",
                "message": (
                    f"{len(docx_versions_not_in_sheet)} previous DOCX version(s) do not appear "
                    "in the Sheet Revision Log (workbook versions may differ from DOCX versions)."
                ),
            }
        )

    latest_sheet_entry = sheet_revisions[-1] if sheet_revisions else None
    latest_docx_entry = prev_docx_revisions[-1] if prev_docx_revisions else None

    return {
        "reconciliation_version": "1.0.0",
        "access_level": access_level,
        "source_sheet_read_only": True,
        "snapshot_changed": snapshot_changed,
        "sheet_revision_count": len(sheet_revisions),
        "prev_docx_revision_count": len(prev_docx_revisions),
        "diff_change_count": len(diff_changes),
        "latest_sheet_entry": latest_sheet_entry,
        "latest_prev_docx_entry": latest_docx_entry,
        "matched_entries": matched_entries,
        "sheet_entries_not_in_docx": sheet_entries_not_in_docx,
        "docx_versions_not_in_sheet": docx_versions_not_in_sheet,
        "discrepancies": discrepancies,
        "limitations": limitations,
    }


def _split_description_bullets(description: Any) -> list[str]:
    text = str(description or "").strip()
    if not text:
        return []
    lines = [line.strip().lstrip("-• ").strip() for line in text.splitlines()]
    return [line for line in lines if line]


def _sheet_entry_to_update_row(
    entry: dict[str, Any],
    *,
    operation_date: str,
    old_version: str,
) -> tuple[dict[str, str], str]:
    ver = str(entry.get("version") or "").strip() or "N/A"
    date_val = str(entry.get("date") or "").strip() or operation_date
    bullets = _split_description_bullets(entry.get("description"))
    if not bullets:
        bullets = [
            f"Cập nhật theo lịch sử tab Tổng quan ({ver})"
            if ver != "N/A"
            else "Cập nhật theo lịch sử tab Tổng quan"
        ]
    source_val = (
        str(entry.get("author") or "").strip()
        or str(entry.get("sheet") or "").strip()
        or "Tổng quan"
    )
    row = build_revision_entry(
        mode="update",
        operation_date=date_val,
        changes=bullets,
        old_version=old_version,
        new_version=ver,
        change_source=source_val,
        sheet_revision_id=str(entry.get("version") or "").strip() or None,
        sheet_modified_time=str(entry.get("date") or "").strip() or None,
    )
    next_version = ver if ver not in {"", "N/A", "chưa cấp"} else old_version
    return row, next_version


def build_revision_entries_from_sheet(
    *,
    mode: str,
    operation_date: str,
    sheet_revisions: list[dict[str, Any]],
    prev_docx_revisions: list[dict[str, Any]] | None = None,
    fallback_changes: list[str] | None = None,
    default_new_version: str | None = None,
) -> list[dict[str, str]]:
    """Build DOCX revision_history rows unified with the Sheet's Tổng quan / Revision Log.

    Never modifies the source Google Sheet.
    - Create mode: if sheet_revisions exist, emits one corresponding row per entry
      (first row as Tạo mới / type A, subsequent rows as Chỉnh sửa / type M); otherwise
      emits the single Tạo mới / type A row.
    - Update mode: preserves prev_docx_revisions verbatim and appends one corresponding
      Chỉnh sửa (type M) row per unsynced entry from Tổng quan / Revision Log. When no
      unsynced Sheet entry exists and fallback_changes are supplied, appends one row
      from fallback_changes.
    """
    if mode not in {"create", "update"}:
        raise ValueError("mode must be create or update")

    if mode == "create":
        if not sheet_revisions:
            return [
                build_revision_entry(
                    mode="create",
                    operation_date=operation_date,
                    new_version=default_new_version,
                )
            ]
        rows: list[dict[str, str]] = []
        first = sheet_revisions[0]
        first_ver = str(first.get("version") or "").strip() or default_new_version
        first_date = str(first.get("date") or "").strip() or operation_date
        rows.append(
            build_revision_entry(
                mode="create",
                operation_date=first_date,
                new_version=first_ver,
                sheet_revision_id=str(first.get("version") or "").strip() or None,
                sheet_modified_time=str(first.get("date") or "").strip() or None,
            )
        )
        running_version = first_ver or "N/A"
        for entry in sheet_revisions[1:]:
            row, running_version = _sheet_entry_to_update_row(
                entry, operation_date=operation_date, old_version=running_version
            )
            rows.append(row)
        return rows

    preserved = [dict(r) for r in (prev_docx_revisions or [])]
    reconciled = reconcile_revisions(
        sheet_revisions=sheet_revisions,
        prev_docx_revisions=preserved,
    )
    unsynced = reconciled["sheet_entries_not_in_docx"]

    running_version = "N/A"
    for prev_row in preserved:
        prev_ver = str(prev_row.get("new_version") or "").strip()
        if prev_ver and prev_ver.lower() not in {"n/a", "chưa cấp"}:
            running_version = prev_ver

    if unsynced:
        for entry in unsynced:
            row, running_version = _sheet_entry_to_update_row(
                entry, operation_date=operation_date, old_version=running_version
            )
            preserved.append(row)
        return preserved

    if fallback_changes:
        preserved.append(
            build_revision_entry(
                mode="update",
                operation_date=operation_date,
                changes=fallback_changes,
                old_version=running_version,
                new_version=default_new_version,
            )
        )
    return preserved


def _cmd_fetch(args: argparse.Namespace) -> int:
    info = parse_google_sheet_url(args.url)
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshot_dest = out_dir / f"sheet_{info['file_id']}.xlsx"

    limitations: list[str] = []
    if args.access_level != "editor":
        limitations.append(_VIEWER_LIMITATION)

    if args.snapshot:
        src = args.snapshot.resolve()
        if not src.is_file():
            payload = {"ok": False, "error": f"Snapshot file not found: {src}"}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 1
        if src != snapshot_dest:
            shutil.copy2(src, snapshot_dest)
        download_result = {
            "downloaded": True,
            "snapshot_path": str(snapshot_dest),
            "content_sha256": _sha256_file(snapshot_dest),
            "file_size_bytes": snapshot_dest.stat().st_size,
            "ingested_from": str(src),
        }
    else:
        download_result = download_sheet_xlsx(args.url, snapshot_dest)
        if not download_result.get("downloaded"):
            payload = {
                "ok": False,
                "url": info["url"],
                "file_id": info["file_id"],
                "access_level": args.access_level,
                "limitations": limitations,
                **download_result,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 1

    raw_input = extract_workbook(snapshot_dest)
    in_sheet_revs = extract_in_sheet_revisions(raw_input)

    drive_revisions: list[dict[str, Any]] = []
    if args.drive_revisions:
        loaded = load_json(args.drive_revisions)
        if isinstance(loaded, dict):
            drive_revisions = list(loaded.get("revisions") or [])
        elif isinstance(loaded, list):
            drive_revisions = loaded

    if drive_revisions:
        revision_source = "drive_api"
        latest_drive = drive_revisions[-1]
        rev_id = latest_drive.get("id")
        mod_time = latest_drive.get("modifiedTime")
        last_user = (latest_drive.get("lastModifyingUser") or {}).get("displayName") or (
            latest_drive.get("lastModifyingUser") or {}
        ).get("emailAddress")
    elif in_sheet_revs:
        revision_source = "sheet_tab"
        rev_id = in_sheet_revs[-1].get("version")
        mod_time = in_sheet_revs[-1].get("date")
        last_user = in_sheet_revs[-1].get("author")
    else:
        revision_source = "local_snapshot"
        rev_id = None
        mod_time = None
        last_user = None

    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {
        "ok": True,
        "source_sheet": {
            "url": info["url"],
            "file_id": info["file_id"],
            "access_level": args.access_level,
            "fetched_at": fetched_at,
            "content_sha256": download_result["content_sha256"],
            "revision_source": revision_source,
            "revision_id": rev_id,
            "modified_time": mod_time,
            "last_modifying_user": last_user,
            "limitations": limitations,
        },
        "snapshot_path": str(snapshot_dest),
        "raw_input_summary": raw_input.get("summary"),
        "in_sheet_revisions": in_sheet_revs,
        "drive_revisions": drive_revisions,
    }

    meta_out = args.meta_output or (out_dir / f"sheet_{info['file_id']}_meta.json")
    save_json(result, meta_out)
    result["meta_path"] = str(meta_out)

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Snapshot saved: {snapshot_dest}")
        print(f"Metadata saved: {meta_out}")
        print(f"Revision source: {revision_source} ({len(in_sheet_revs)} in-sheet entries)")
        for lim in limitations:
            print(f"Note: {lim}")
    return 0


def _cmd_reconcile(args: argparse.Namespace) -> int:
    sheet_meta = load_json(args.sheet_meta)
    prev_sheet_meta = load_json(args.prev_sheet_meta) if args.prev_sheet_meta else None
    prev_docx_revs: list[dict[str, Any]] = []
    if args.prev_docx_revisions:
        loaded_docx = load_json(args.prev_docx_revisions)
        if isinstance(loaded_docx, dict):
            prev_docx_revs = list(loaded_docx.get("revision_history") or [])
        elif isinstance(loaded_docx, list):
            prev_docx_revs = loaded_docx
    diff_report = load_json(args.diff) if args.diff else None

    sheet_revs = list(sheet_meta.get("in_sheet_revisions") or [])
    report = reconcile_revisions(
        sheet_revisions=sheet_revs,
        prev_docx_revisions=prev_docx_revs,
        diff_report=diff_report,
        source_sheet=sheet_meta.get("source_sheet"),
        prev_source_sheet=(prev_sheet_meta or {}).get("source_sheet"),
    )

    if args.output:
        save_json(report, args.output)

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Reconciliation: {report['sheet_revision_count']} sheet rows, "
            f"{report['prev_docx_revision_count']} prev DOCX rows, "
            f"{report['diff_change_count']} diff change(s), "
            f"{len(report['discrepancies'])} discrepancy(ies)."
        )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch Google Sheets snapshot and reconcile revision history."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch or ingest a Google Sheet .xlsx snapshot.")
    p_fetch.add_argument("--url", required=True, help="Google Sheets URL")
    p_fetch.add_argument("--output-dir", required=True, type=Path, help="Work output directory")
    p_fetch.add_argument(
        "--snapshot",
        type=Path,
        default=None,
        help="Optional local .xlsx exported via plugin/browser for authenticated Sheets",
    )
    p_fetch.add_argument(
        "--access-level",
        default="viewer",
        choices=["viewer", "editor", "unknown"],
        help="Known Google Sheets permission level (default: viewer)",
    )
    p_fetch.add_argument(
        "--drive-revisions",
        type=Path,
        default=None,
        help="Optional Google Drive API revisions JSON (only available with Editor access)",
    )
    p_fetch.add_argument("--meta-output", type=Path, default=None, help="Output metadata JSON path")
    p_fetch.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")

    p_rec = sub.add_parser(
        "reconcile",
        help="Reconcile Sheet revision log, previous DOCX revisions, and IR diff.",
    )
    p_rec.add_argument("--sheet-meta", required=True, type=Path, help="Metadata JSON from fetch")
    p_rec.add_argument("--prev-sheet-meta", type=Path, default=None, help="Previous sheet metadata")
    p_rec.add_argument(
        "--prev-docx-revisions",
        type=Path,
        default=None,
        help="JSON list or IR containing previous DOCX revision_history",
    )
    p_rec.add_argument("--diff", type=Path, default=None, help="Optional diff_ir.py JSON output")
    p_rec.add_argument(
        "--output", type=Path, default=None, help="Optional reconciliation JSON path"
    )
    p_rec.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")

    args = parser.parse_args()
    if args.command == "fetch":
        sys.exit(_cmd_fetch(args))
    if args.command == "reconcile":
        sys.exit(_cmd_reconcile(args))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
