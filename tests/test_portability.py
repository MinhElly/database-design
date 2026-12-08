"""Portability, CLI independence, and workspace path safety tests (Phase 2).

Verifies:
- PORT-01: Direct execution of all 4 CLI scripts from repo root, external
  project workspaces, paths containing spaces and Unicode/Vietnamese characters,
  and projects containing their own `scripts/` package (namespace collision).
- PORT-02: Workspace-relative and absolute ERD artifact path resolution across
  `ir_utils`, `qa_check`, `diff_ir`, and `build_docx` when CWD != workspace_root,
  preserving path traversal, out-of-workspace, symlink/junction, corruption,
  and fingerprint checks in both Create Mode and Update Mode.
- PORT-03 / Security hygiene: Clean Skill distribution allowlist excludes
  internal templates, workbooks, caches, and private files while remaining
  fully functional from a separate directory.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from docx import Document
from PIL import Image

from install_skill import SKILL_FILES
from scripts import build_docx, diff_ir, ir_utils, qa_check

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_SCRIPTS = (
    "parse_input.py",
    "qa_check.py",
    "diff_ir.py",
    "build_docx.py",
)
CLEAN_SKILL_ALLOWLIST_FILES = SKILL_FILES


def _copy_clean_skill(dest_dir: Path) -> Path:
    """Create a clean, allowlisted Skill copy without tests, .venv, .git, or local files."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel_file in CLEAN_SKILL_ALLOWLIST_FILES:
        src = REPO_ROOT / rel_file
        dst = dest_dir / rel_file
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return dest_dir


def _make_png(path: Path, width: int = 400, height: int = 240) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), color=(30, 58, 138))
    img.save(path, format="PNG")
    return path


def _make_synthetic_workbook(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tables"
    ws.append(["Table", "Column", "Type", "Nullable", "Key", "Description"])
    ws.append(["users", "id", "BIGINT", "N", "PK", "Primary key"])
    ws.append(["users", "email", "VARCHAR(255)", "N", "UQ", "User email"])
    wb.save(path)
    wb.close()
    return path


def _make_synthetic_ir(
    *,
    image_path: str,
    spec_path: str | None = None,
    version: str = "1.0",
) -> dict[str, Any]:
    erd_entry: dict[str, Any] = {
        "id": "ERD-ALL",
        "renderer_version": "diagram-design@2.6",
        "level": 1,
        "diagram_type": "db-schema",
        "module": "core",
        "title": "Core Schema ERD",
        "caption": "Figure 1: Core Schema",
        "tables": ["users"],
        "stub_tables": [],
        "image_path": image_path,
    }
    if spec_path is not None:
        erd_entry["spec_path"] = spec_path

    ir: dict[str, Any] = {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "target_dbms_version": "16",
        "metadata": {
            "system_name": "Sanitized Portable OMS",
            "version": version,
        },
        "revision_history": [
            {
                "change_date": "2026-12-07",
                "change_type": "Create",
                "old_version": "0.0",
                "new_version": version,
                "change_desc": "Initial synthetic design",
            }
        ],
        "modules": [{"name": "core", "description": "Core module", "source": "sheet"}],
        "tables": [
            {
                "name": "users",
                "module": "core",
                "description": "Users table",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "email",
                        "data_type": "VARCHAR(255)",
                        "unique": True,
                        "nullable": False,
                    },
                ],
                "constraints": {
                    "primary_key": {"name": "pk_users", "columns": ["id"]},
                },
                "indexes": [],
            }
        ],
        "erd_diagrams": [erd_entry],
    }
    erd_entry["content_hash"] = ir_utils.compute_erd_fingerprint(
        ir,
        erd_entry,
        renderer_version="diagram-design@2.6",
    )
    return ir


def _make_synthetic_template(path: Path, *, manual_note: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_paragraph("System: {{system_name}}")
    doc.add_paragraph("Version: {{version}}")
    if manual_note:
        doc.add_paragraph(manual_note)

    # Revision history table (tbl:0)
    rev_tbl = doc.add_table(rows=2, cols=3)
    rev_tbl.cell(0, 0).text = "Date"
    rev_tbl.cell(0, 1).text = "Version"
    rev_tbl.cell(0, 2).text = "Summary"
    rev_tbl.cell(1, 0).text = "2026-12-01"
    rev_tbl.cell(1, 1).text = "1.0"
    rev_tbl.cell(1, 2).text = "Baseline"

    # ERD repeating block (p:erd_title + p:erd_img)
    doc.add_paragraph("ERD Title: {{erd_title}}")
    doc.add_paragraph("{{erd_image}}")

    # Table catalog & columns (tbl:1)
    col_tbl = doc.add_table(rows=2, cols=3)
    col_tbl.cell(0, 0).text = "Column"
    col_tbl.cell(0, 1).text = "Type"
    col_tbl.cell(0, 2).text = "Key"
    col_tbl.cell(1, 0).text = "{{col_name}}"
    col_tbl.cell(1, 1).text = "{{col_type}}"
    col_tbl.cell(1, 2).text = "{{col_key}}"

    doc.add_paragraph("Table: {{table_name}} | PK: {{pk}}")
    doc.save(str(path))
    return path


def _make_mapping_for_template(
    inspection: dict[str, Any],
    *,
    update_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    para_by_text = {el["text"]: el for el in inspection["elements"] if el["kind"] == "paragraph"}
    erd_title_el = para_by_text["ERD Title: {{erd_title}}"]
    erd_img_el = para_by_text["{{erd_image}}"]

    mapping: dict[str, Any] = {
        "mapping_version": "1.0.0",
        "template_content_sha256": inspection["source"]["content_sha256"],
        "erd_policy": {
            "required": True,
            "status": "ready",
            "semantic_review_completed": True,
        },
        "operations": [
            {
                "id": "sys-name",
                "op": "replace_paragraph_token",
                "target": para_by_text["System: {{system_name}}"]["ref"],
                "token": "{{system_name}}",
                "source": "metadata.system_name",
                "required": True,
            },
            {
                "id": "doc-ver",
                "op": "replace_paragraph_token",
                "target": para_by_text["Version: {{version}}"]["ref"],
                "token": "{{version}}",
                "source": "metadata.version",
                "required": True,
            },
            {
                "id": "rev-history",
                "op": "populate_table_rows",
                "target": "tbl:0",
                "source": "revision_history",
                "template_row_index": 1,
                "preserve_existing_rows": update_context is not None,
                "columns": [
                    {"col_index": 0, "source": "change_date"},
                    {"col_index": 1, "source": "new_version"},
                    {"col_index": 2, "source": "change_desc"},
                ],
            },
            {
                "id": "erd-blocks",
                "op": "repeat_block",
                "source": "erd_diagrams",
                "block": {
                    "start_body_index": erd_title_el["body_index"],
                    "end_body_index": erd_img_el["body_index"],
                },
                "item_operations": [
                    {
                        "op": "replace_paragraph_token",
                        "relative_ref": "p:0",
                        "token": "{{erd_title}}",
                        "source": "title",
                    },
                    {
                        "id": "erd-img",
                        "op": "insert_erd_image",
                        "relative_ref": "p:1",
                        "token": "{{erd_image}}",
                        "source": "image_path",
                    },
                ],
            },
            {
                "id": "users-cols",
                "op": "populate_table_rows",
                "target": "tbl:1",
                "source": "tables.0.columns",
                "template_row_index": 1,
                "columns": [
                    {"col_index": 0, "source": "name"},
                    {"col_index": 1, "source": "data_type"},
                    {"col_index": 2, "source": "$derived.key_flag"},
                ],
            },
            {
                "id": "table-summary",
                "op": "replace_paragraph_token",
                "target": para_by_text["Table: {{table_name}} | PK: {{pk}}"]["ref"],
                "replacements": [
                    {"token": "{{table_name}}", "source": "tables.0.name"},
                    {"token": "{{pk}}", "source": "tables.0.constraints.primary_key.columns"},
                ],
            },
        ],
    }
    if update_context is not None:
        mapping["update_context"] = update_context
    return mapping


def _run_cli(
    script_path: Path,
    args: list[str],
    *,
    cwd: Path,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(script_path), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


# ---------------------------------------------------------------------------
# PORT-01: CLI Portability & Namespace Collision Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("script_name", CLI_SCRIPTS)
def test_cli_direct_help_from_repo_root_and_external_workspace(
    tmp_path: Path,
    script_name: str,
) -> None:
    """All 4 CLI scripts run directly via file path from repo root and external CWD."""
    script_path = REPO_ROOT / "scripts" / script_name

    res_root = _run_cli(script_path, ["--help"], cwd=REPO_ROOT)
    assert res_root.returncode == 0, res_root.stderr

    ext_project = tmp_path / "external_project"
    ext_project.mkdir()
    res_ext = _run_cli(script_path, ["--help"], cwd=ext_project)
    assert res_ext.returncode == 0, res_ext.stderr


def test_cli_module_invocation_remains_backward_compatible() -> None:
    """Existing `python -m scripts.<module>` invocation from repo root remains intact."""
    for mod in ("scripts.parse_input", "scripts.qa_check", "scripts.diff_ir", "scripts.build_docx"):
        proc = subprocess.run(
            [sys.executable, "-m", mod, "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{mod} failed: {proc.stderr}"


@pytest.mark.parametrize(
    "skill_parent",
    [
        "My Skill Dir With Spaces",
        "Thư mục Kỹ năng Tiếng Việt",
    ],
)
@pytest.mark.parametrize("caller", ["project", "repository"])
def test_cli_functional_execution_with_spaces_unicode_and_scripts_collision(
    tmp_path: Path,
    skill_parent: str,
    caller: str,
) -> None:
    """All 4 CLIs work functionally from a user project that has its own `scripts/` package."""
    skill_dir = _copy_clean_skill(tmp_path / skill_parent / "database-design")

    # Separate user project with a conflicting `scripts/` package AND PYTHONPATH=.
    user_project = tmp_path / "Dự án Khách hàng"
    user_project.mkdir()
    poison_scripts = user_project / "scripts"
    poison_scripts.mkdir()
    (poison_scripts / "__init__.py").write_text("", encoding="utf-8")
    (poison_scripts / "ir_utils.py").write_text(
        'raise RuntimeError("Collision: imported user project scripts.ir_utils!")\n',
        encoding="utf-8",
    )
    (poison_scripts / "qa_check.py").write_text(
        'raise RuntimeError("Collision: imported user project scripts.qa_check!")\n',
        encoding="utf-8",
    )
    collision_env = {"PYTHONPATH": str(user_project)}
    # Exercise legacy Windows pipe encoding without depending on the host locale.
    collision_env["PYTHONIOENCODING"] = "cp1252"
    caller_cwd = user_project if caller == "project" else REPO_ROOT

    work_dir = user_project / "work space tạm"
    work_dir.mkdir()

    # 1. parse_input.py
    wb_path = _make_synthetic_workbook(work_dir / "input.xlsx")
    raw_out = work_dir / "raw_input.json"
    res_parse = _run_cli(
        skill_dir / "scripts" / "parse_input.py",
        ["--input", str(wb_path), "--output", str(raw_out)],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_parse.returncode == 0, res_parse.stderr
    raw_data = json.loads(raw_out.read_text(encoding="utf-8"))
    assert raw_data["raw_input_version"] == "1.0.0"

    # 2. qa_check.py (design & delivery with relative ERD artifact inside work_dir)
    _make_png(work_dir / "diagrams" / "erd_core.png")
    (work_dir / "diagrams" / "erd_core.html").write_text("<svg></svg>", encoding="utf-8")
    ir_data = _make_synthetic_ir(
        image_path="diagrams/erd_core.png",
        spec_path="diagrams/erd_core.html",
    )
    ir_path = work_dir / "design_ir.json"
    ir_path.write_text(json.dumps(ir_data, ensure_ascii=False, indent=2), encoding="utf-8")

    res_qa = _run_cli(
        skill_dir / "scripts" / "qa_check.py",
        [
            "--ir",
            str(ir_path),
            "--stage",
            "delivery",
            "--check-erd-artifacts",
            "--workspace-root",
            str(work_dir),
            "--json",
        ],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_qa.returncode == 0, res_qa.stderr
    qa_payload = json.loads(res_qa.stdout)
    assert qa_payload["passed"] is True

    # 3. diff_ir.py
    ir_v2 = copy.deepcopy(ir_data)
    ir_v2["metadata"]["version"] = "1.1"
    ir_v2_path = work_dir / "design_ir_v2.json"
    ir_v2_path.write_text(json.dumps(ir_v2, ensure_ascii=False, indent=2), encoding="utf-8")
    diff_out = work_dir / "diff_report.json"

    res_diff = _run_cli(
        skill_dir / "scripts" / "diff_ir.py",
        [
            "--previous",
            str(ir_path),
            "--current",
            str(ir_v2_path),
            "--scope",
            "partial",
            "--output",
            str(diff_out),
        ],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_diff.returncode == 0, res_diff.stderr
    diff_payload = json.loads(diff_out.read_text(encoding="utf-8"))
    assert diff_payload["diff_version"] == "1.0.0"

    # 4. build_docx.py inspect -> build -> verify
    tpl_path = _make_synthetic_template(work_dir / "template.docx")
    insp_path = work_dir / "template_structure.json"
    res_insp = _run_cli(
        skill_dir / "scripts" / "build_docx.py",
        ["inspect", "--template", str(tpl_path), "--output", str(insp_path)],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_insp.returncode == 0, res_insp.stderr

    inspection = json.loads(insp_path.read_text(encoding="utf-8"))
    mapping_path = work_dir / "mapping.json"
    mapping_path.write_text(
        json.dumps(_make_mapping_for_template(inspection), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    out_docx = work_dir / "TKCSDL_out.docx"
    res_build = _run_cli(
        skill_dir / "scripts" / "build_docx.py",
        [
            "build",
            "--template",
            str(tpl_path),
            "--ir",
            str(ir_path),
            "--mapping",
            str(mapping_path),
            "--workspace-root",
            str(work_dir),
            "--output",
            str(out_docx),
        ],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_build.returncode == 0, res_build.stderr

    res_verify = _run_cli(
        skill_dir / "scripts" / "build_docx.py",
        [
            "verify",
            "--template",
            str(tpl_path),
            "--ir",
            str(ir_path),
            "--mapping",
            str(mapping_path),
            "--workspace-root",
            str(work_dir),
            "--docx",
            str(out_docx),
            "--json",
        ],
        cwd=caller_cwd,
        extra_env=collision_env,
    )
    assert res_verify.returncode == 0, res_verify.stderr
    verify_payload = json.loads(res_verify.stdout)
    assert verify_payload["passed"] is True
    assert verify_payload["document_status"] == "draft"  # No rendered pages were inspected.

    # Design IR remains portable (relative image_path/spec_path were not mutated to absolute)
    persisted_ir = json.loads(ir_path.read_text(encoding="utf-8"))
    assert persisted_ir["erd_diagrams"][0]["image_path"] == "diagrams/erd_core.png"
    assert persisted_ir["erd_diagrams"][0]["spec_path"] == "diagrams/erd_core.html"


# ---------------------------------------------------------------------------
# PORT-02: Workspace Path Resolution, Security & Update Mode Regression Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("relative_root", [False, True])
def test_workspace_relative_and_absolute_paths_when_cwd_differs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative_root: bool,
) -> None:
    """Relative and valid absolute ERD paths work when CWD != workspace_root (incl. Unicode)."""
    other_cwd = tmp_path / "other_cwd"
    other_cwd.mkdir()
    work_dir = tmp_path / "Không gian làm việc TKCSDL"
    png_path = _make_png(work_dir / "diagrams" / "erd_core.png")
    html_path = work_dir / "diagrams" / "erd_core.html"
    html_path.write_text("<svg></svg>", encoding="utf-8")

    monkeypatch.chdir(other_cwd)
    if relative_root:
        work_dir = Path(os.path.relpath(work_dir, other_cwd))

    # 1. Relative image_path + relative spec_path
    ir_rel = _make_synthetic_ir(
        image_path="diagrams/erd_core.png",
        spec_path="diagrams/erd_core.html",
    )
    fp = ir_rel["erd_diagrams"][0]["content_hash"]
    reusable, reason = ir_utils.can_reuse_erd_artifact(
        ir_rel["erd_diagrams"][0], fp, workspace_root=work_dir
    )
    assert reusable is True and reason == "reusable"

    qa_rel = qa_check.evaluate_erd_artifacts(
        ir_rel,
        workspace_root=work_dir,
        expected_fingerprints={"ERD-ALL": fp},
    )
    assert qa_rel.passed is True, qa_rel.errors

    # Stale fingerprint is still rejected
    qa_stale = qa_check.evaluate_erd_artifacts(
        ir_rel,
        workspace_root=work_dir,
        expected_fingerprints={"ERD-ALL": "0" * 64},
    )
    assert not qa_stale.passed
    assert any(err.code == "QA-ERD-STALE" for err in qa_stale.errors)

    # 2. Valid absolute paths inside workspace_root continue working
    ir_abs = _make_synthetic_ir(
        image_path=str(png_path.resolve()),
        spec_path=str(html_path.resolve()),
    )
    qa_abs = qa_check.evaluate_erd_artifacts(ir_abs, workspace_root=work_dir)
    assert qa_abs.passed is True, qa_abs.errors


def test_workspace_path_safety_blocks_traversal_outside_absolute_and_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Path traversal, out-of-workspace absolute paths, and corrupt PNGs are strictly blocked."""
    other_cwd = tmp_path / "cwd_outside"
    other_cwd.mkdir()
    work_dir = tmp_path / "safe_workspace"
    work_dir.mkdir()
    outside_png = _make_png(tmp_path / "outside_secret.png")
    outside_html = tmp_path / "outside_secret.html"
    outside_html.write_text("<svg></svg>", encoding="utf-8")

    monkeypatch.chdir(other_cwd)

    # 1. Relative traversal `../outside_secret.png` & `../outside_secret.html`
    ir_trav = _make_synthetic_ir(
        image_path="../outside_secret.png",
        spec_path="../outside_secret.html",
    )
    reusable, reason = ir_utils.can_reuse_erd_artifact(
        ir_trav["erd_diagrams"][0],
        ir_trav["erd_diagrams"][0]["content_hash"],
        workspace_root=work_dir,
    )
    assert reusable is False and reason == "image_path_outside_workspace"

    qa_trav = qa_check.evaluate_erd_artifacts(ir_trav, workspace_root=work_dir)
    assert not qa_trav.passed
    assert sum(1 for e in qa_trav.errors if e.code == "QA-ERD-PATH-UNSAFE") == 2

    # 2. Absolute path outside workspace_root
    ir_out_abs = _make_synthetic_ir(
        image_path=str(outside_png.resolve()),
        spec_path=str(outside_html.resolve()),
    )
    qa_out_abs = qa_check.evaluate_erd_artifacts(ir_out_abs, workspace_root=work_dir)
    assert not qa_out_abs.passed
    assert sum(1 for e in qa_out_abs.errors if e.code == "QA-ERD-PATH-UNSAFE") == 2

    # 3. DOCX build rejects traversal path with DOCX-ERD-PATH-UNSAFE
    tpl = _make_synthetic_template(work_dir / "tpl.docx")
    insp = build_docx.inspect_template(tpl)
    mapping = _make_mapping_for_template(insp)
    build_rep = build_docx.build_docx(
        ir_trav,
        tpl,
        mapping,
        work_dir / "out_unsafe.docx",
        workspace_root=work_dir,
    )
    assert not build_rep.passed
    assert any(e.code == "DOCX-ERD-PATH-UNSAFE" for e in build_rep.errors)
    assert build_rep.document_status == "draft"

    # 4. Corrupt PNG inside workspace still fails with QA-ERD-PNG-CORRUPT
    bad_png = work_dir / "diagrams" / "corrupt.png"
    bad_png.parent.mkdir(parents=True, exist_ok=True)
    bad_png.write_bytes(b"not-a-valid-png")
    ir_corrupt = _make_synthetic_ir(image_path="diagrams/corrupt.png")
    qa_corrupt = qa_check.evaluate_erd_artifacts(ir_corrupt, workspace_root=work_dir)
    assert not qa_corrupt.passed
    assert any(e.code == "QA-ERD-PNG-CORRUPT" for e in qa_corrupt.errors)


def test_workspace_path_safety_blocks_symlink_or_junction_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Symlink or Windows directory junction escaping workspace_root must be rejected."""
    other_cwd = tmp_path / "cwd_dir"
    other_cwd.mkdir()
    work_dir = tmp_path / "workspace"
    work_dir.mkdir()
    outside_dir = tmp_path / "outside_dir"
    _make_png(outside_dir / "secret.png")

    escape_rel: str | None = None
    symlink_file = work_dir / "link_secret.png"
    try:
        symlink_file.symlink_to(outside_dir / "secret.png")
        escape_rel = "link_secret.png"
    except (OSError, NotImplementedError):
        # On Windows without Developer Mode/admin symlink privilege, test NTFS junction.
        if sys.platform == "win32":
            junction_dir = work_dir / "linked_dir"
            try:
                import _winapi

                _winapi.CreateJunction(str(outside_dir), str(junction_dir))
                if (junction_dir / "secret.png").exists():
                    escape_rel = "linked_dir/secret.png"
            except (ImportError, AttributeError, OSError):
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(junction_dir), str(outside_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode == 0 and (junction_dir / "secret.png").exists():
                    escape_rel = "linked_dir/secret.png"

    if escape_rel is None:
        pytest.skip("Environment does not permit creating symlinks or NTFS junctions")

    monkeypatch.chdir(other_cwd)
    assert ir_utils.is_safe_workspace_path(Path(escape_rel), work_dir) is False

    ir_escape = _make_synthetic_ir(image_path=escape_rel)
    qa_rep = qa_check.evaluate_erd_artifacts(ir_escape, workspace_root=work_dir)
    assert not qa_rep.passed
    assert any(e.code == "QA-ERD-PATH-UNSAFE" for e in qa_rep.errors)

    reusable, reason = ir_utils.can_reuse_erd_artifact(
        ir_escape["erd_diagrams"][0],
        ir_escape["erd_diagrams"][0]["content_hash"],
        workspace_root=work_dir,
    )
    assert reusable is False and reason == "image_path_outside_workspace"

    # Isolate spec boundary checks from image rejection, using the same real link.
    _make_png(work_dir / "safe.png")
    ir_spec_escape = _make_synthetic_ir(image_path="safe.png", spec_path=escape_rel)
    entry = ir_spec_escape["erd_diagrams"][0]
    reusable, reason = ir_utils.can_reuse_erd_artifact(
        entry,
        entry["content_hash"],
        workspace_root=work_dir,
    )
    assert not reusable and reason == "spec_path_outside_workspace"
    assert not qa_check.evaluate_erd_artifacts(ir_spec_escape, workspace_root=work_dir).passed


def test_update_mode_and_selective_erd_reuse_with_relative_paths_from_other_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Update Mode selective ERD reuse and DOCX build/verify pass with relative paths."""
    other_cwd = tmp_path / "caller_project"
    other_cwd.mkdir()
    work_dir = tmp_path / "work dir Update"
    _make_png(work_dir / "diagrams" / "erd_core.png")
    (work_dir / "diagrams" / "erd_core.html").write_text("<svg></svg>", encoding="utf-8")

    prev_ir = _make_synthetic_ir(
        image_path="diagrams/erd_core.png",
        spec_path="diagrams/erd_core.html",
        version="1.0",
    )
    updated_ir = copy.deepcopy(prev_ir)
    updated_ir["metadata"]["version"] = "1.1"
    updated_ir["revision_history"] = [
        {
            "change_date": "2026-12-07",
            "change_type": "Update",
            "old_version": "1.0",
            "new_version": "1.1",
            "change_desc": "Metadata-only update preserving unchanged ERD",
        }
    ]

    manual_snippet = "Manual Architecture Rationale — must stay preserved."
    prev_docx = _make_synthetic_template(
        work_dir / "previous_tkcsdl.docx",
        manual_note=manual_snippet,
    )
    prev_sha = ir_utils.compute_file_sha256(prev_docx)

    monkeypatch.chdir(other_cwd)

    plan = diff_ir.plan_selective_erd_updates(
        prev_ir,
        updated_ir,
        renderer_version="diagram-design@2.6",
        workspace_root=work_dir,
    )
    assert [d["id"] for d in plan["reusable"]] == ["ERD-ALL"]
    assert plan["regenerate"] == []

    insp = build_docx.inspect_template(prev_docx)
    mapping = _make_mapping_for_template(
        insp,
        update_context={
            "previous_docx_sha256": prev_sha,
            "confirmation": {
                "approval_reference": "synthetic test confirmation",
                "previous_docx_sha256": prev_sha,
                "proposed_ir_sha256": ir_utils.compute_content_hash(updated_ir),
            },
            "preserved_manual_snippets": [manual_snippet],
            "expected_revision_versions": ["1.0", "1.1"],
            "baseline_complete": True,
        },
    )
    out_docx = work_dir / "updated_tkcsdl_v1.1.docx"
    report = build_docx.build_docx(
        updated_ir,
        prev_docx,
        mapping,
        out_docx,
        workspace_root=work_dir,
        previous_docx_path=prev_docx,
    )
    assert report.passed is True, report.errors
    assert report.document_status == "draft"  # No rendered-page review evidence.
    assert ir_utils.compute_file_sha256(prev_docx) == prev_sha
    verified = build_docx.verify_docx(
        prev_docx,
        updated_ir,
        mapping,
        out_docx,
        workspace_root=work_dir,
        previous_docx_path=prev_docx,
    )
    assert verified.passed, verified.errors


def test_clean_skill_distribution_excludes_sensitive_and_local_files(tmp_path: Path) -> None:
    """Clean allowlist export contains all required Skill files and zero forbidden artifacts."""
    dist_dir = _copy_clean_skill(tmp_path / "dist" / "database-design")

    # Required core files exist
    assert (dist_dir / "SKILL.md").is_file()
    assert (dist_dir / "requirements.txt").is_file()
    assert (dist_dir / "assets" / "ir.schema.json").is_file()
    for script_name in CLI_SCRIPTS:
        assert (dist_dir / "scripts" / script_name).is_file()

    # Forbidden files / directories absent
    all_files = [p for p in dist_dir.rglob("*") if p.is_file()]
    assert {p.relative_to(dist_dir).as_posix() for p in all_files} == set(
        CLEAN_SKILL_ALLOWLIST_FILES
    )
    forbidden_suffixes = {".docx", ".doc", ".dotx", ".xlsx", ".xlsm", ".xls", ".pyc"}
    for fpath in all_files:
        assert fpath.suffix.lower() not in forbidden_suffixes, f"Forbidden file: {fpath}"
        assert "__pycache__" not in fpath.parts
        assert ".venv" not in fpath.parts
        assert ".git" not in fpath.parts
        assert fpath.name != "brand-profile.json"
        assert not fpath.name.startswith(".env")


def test_clean_export_ignores_unlisted_files_inside_allowed_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _copy_clean_skill(tmp_path / "source")
    for rel in ("scripts/secret.py", "references/private.md", "assets/private.json", ".env"):
        (source / rel).write_text("synthetic private sentinel", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "REPO_ROOT", source)
    exported = _copy_clean_skill(tmp_path / "export")
    assert {p.relative_to(exported).as_posix() for p in exported.rglob("*") if p.is_file()} == set(
        CLEAN_SKILL_ALLOWLIST_FILES
    )


@pytest.mark.parametrize("bad_spec", ["../outside.svg", "absolute", "missing.svg"])
def test_reuse_and_qa_reject_bad_spec_with_valid_image(tmp_path: Path, bad_spec: str) -> None:
    workspace = tmp_path / "workspace"
    _make_png(workspace / "image.png")
    outside = tmp_path / "outside.svg"
    outside.write_text("<svg/>", encoding="utf-8")
    if bad_spec == "absolute":
        bad_spec = str(outside)
    ir = _make_synthetic_ir(image_path="image.png", spec_path=bad_spec)
    entry = ir["erd_diagrams"][0]
    reusable, reason = ir_utils.can_reuse_erd_artifact(
        entry,
        entry["content_hash"],
        workspace_root=workspace,
    )
    assert not reusable
    assert reason == (
        "spec_file_missing" if bad_spec == "missing.svg" else "spec_path_outside_workspace"
    )
    assert not qa_check.evaluate_erd_artifacts(ir, workspace_root=workspace).passed


def test_missing_image_and_no_workspace_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert ir_utils.resolve_workspace_path("image.png") == Path("image.png")
    _make_png(tmp_path / "image.png")
    ir = _make_synthetic_ir(image_path="image.png")
    entry = ir["erd_diagrams"][0]
    assert ir_utils.can_reuse_erd_artifact(entry, entry["content_hash"])[0]
    entry["image_path"] = "missing.png"
    assert ir_utils.can_reuse_erd_artifact(entry, entry["content_hash"])[1] == "image_file_missing"
    assert not qa_check.evaluate_erd_artifacts(ir, workspace_root=tmp_path).passed
