"""Install a clean shared Skill snapshot into project-local discovery paths.

The repository root is the only authoring source. Never link the whole source
repository: it may contain private runtime inputs excluded from this allowlist.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent
SKILL_FILES = (
    "SKILL.md",
    "README.md",
    "requirements.txt",
    "install_skill.py",
    "assets/README.md",
    "assets/ir.schema.json",
    "assets/brand-profile.example.json",
    "references/input-schema.md",
    "references/checklist-standards.md",
    "references/rules-3nf.md",
    "references/rules-performance.md",
    "references/rules-erd-partition.md",
    "references/doc-structure.md",
    "references/update-mode.md",
    "references/output-contract.md",
    "scripts/__init__.py",
    "scripts/ensure_runtime.py",
    "scripts/ir_utils.py",
    "scripts/fetch_sheet.py",
    "scripts/parse_input.py",
    "scripts/qa_check.py",
    "scripts/diff_ir.py",
    "scripts/export_drawio.py",
    "scripts/build_docx.py",
)


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(
            getattr(path.lstat(), "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        )
    except FileNotFoundError:
        return False


def _inside(path: Path, root: Path) -> None:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes project: {path}")


def _regular_file(path: Path, root: Path) -> None:
    _inside(path, root)
    for parent in (path, *path.relative_to(root).parents):
        candidate = parent if parent.is_absolute() else root / parent
        if _is_link(candidate):
            raise ValueError(f"Linked source or installed file is not allowed: {candidate}")
    if not path.is_file():
        raise ValueError(f"Required file missing: {path}")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_contents(shared: Path) -> None:
    pending = [shared]
    directories = {str(Path(p).parent).replace("\\", "/") for p in SKILL_FILES}
    directories.update({"__pycache__", "scripts/__pycache__"})
    while pending:
        for path in pending.pop().iterdir():
            relative = path.relative_to(shared).as_posix()
            if _is_link(path):
                raise ValueError(f"Linked file in managed snapshot: {path}")
            if path.is_dir() and relative in directories:
                pending.append(path)
            elif path.is_file() and (
                relative in SKILL_FILES
                or (path.parent.name == "__pycache__" and path.suffix in {".pyc", ".pyo"})
            ):
                continue
            else:
                raise ValueError(f"Unlisted installed file; preserving it: {path}")


def _link_directory(link: Path, target: Path) -> None:
    try:
        link.symlink_to(os.path.relpath(target, link.parent), target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        # Windows junctions require no Developer Mode/admin symlink privilege.
        # Paths are environment values, never interpolated into shell code.
        powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if powershell is None:
            raise OSError("Creating a Windows junction requires PowerShell") from None
        env = os.environ.copy()
        env["DATABASE_DESIGN_LINK"] = str(link)
        env["DATABASE_DESIGN_TARGET"] = str(target)
        subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference='Stop'; New-Item -ItemType Junction "
                "-Path $env:DATABASE_DESIGN_LINK -Value $env:DATABASE_DESIGN_TARGET | Out-Null",
            ],
            env=env,
            check=True,
            capture_output=True,
        )


def _owned_snapshot(path: Path, hashes: dict) -> None:
    if not path.is_dir() or _is_link(path):
        raise ValueError(f"Managed copy missing or linked: {path}")
    _check_contents(path)
    for relative, digest in hashes.items():
        _regular_file(path / relative, path)
        if _sha(path / relative) != digest:
            raise ValueError(f"Installed file was edited; preserving it: {path / relative}")


def _copy_snapshot(source: Path, target: Path) -> None:
    for relative in SKILL_FILES:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, destination)


def install(
    project_root: Path,
    *,
    source_root: Path = SOURCE_ROOT,
    check: bool = False,
    refresh: bool = False,
    scope: str = "project",
    user_root: Path | None = None,
    copy_claude: bool = False,
    uninstall: bool = False,
) -> dict:
    """Manage owned snapshots only; copy fallback needs no link privileges."""
    project = (user_root or Path.home()).resolve() if scope == "user" else project_root.resolve()
    source = source_root.resolve()
    if not project.is_dir():
        raise ValueError("Installation root must be an existing directory")
    shared = project / ".agents/skills/database-design"
    claude = project / ".claude/skills/database-design"
    marker = shared.parent / ".database-design-install.json"
    for path in (shared, claude.parent, marker):
        _inside(path, project)
        for parent in path.parents:
            if parent == project:
                break
            if _is_link(parent):
                raise ValueError(f"Linked discovery parent is not supported: {parent}")
    if _is_link(shared) or _is_link(marker):
        raise ValueError("Shared directory and installation marker must not be links")
    previous = None
    exists = shared.exists() or marker.exists()
    if exists:
        if not marker.is_file() or not shared.is_dir():
            raise ValueError("Existing installation is not owned by this installer")
        previous = json.loads(marker.read_text(encoding="utf-8-sig"))
        previous_files = set(previous.get("files", {}))
        legacy_files_v1 = set(SKILL_FILES) - {
            "install_skill.py",
            "references/output-contract.md",
            "scripts/ensure_runtime.py",
        }
        legacy_files_v2 = set(SKILL_FILES) - {"scripts/ensure_runtime.py"}
        legacy_files_v3 = set(SKILL_FILES) - {"references/checklist-standards.md"}
        if previous.get("format") != 1 or previous_files not in (
            set(SKILL_FILES),
            legacy_files_v1,
            legacy_files_v2,
            legacy_files_v3,
        ):
            raise ValueError("Unrecognized installation marker")
        _owned_snapshot(shared, previous["files"])
    elif check or uninstall:
        raise ValueError("Skill is not installed in this scope")
    if os.path.lexists(claude):
        if _is_link(claude):
            if claude.resolve() != shared:
                raise ValueError(f"Refusing to replace a foreign Claude link: {claude}")
        elif previous and previous.get("claude_mode") == "copy":
            _owned_snapshot(claude, previous["files"])
        else:
            raise ValueError(f"Refusing to replace an existing Claude Skill: {claude}")
    elif check:
        raise ValueError("Claude discovery link/copy is missing")
    if uninstall:
        # Every path was resolved, checked for ownership/local edits, and confined above.
        if os.path.lexists(claude):
            if claude.is_symlink():
                claude.unlink()
            elif _is_link(claude):
                claude.rmdir()  # Remove only the junction, never its target.
            else:
                _inside(claude, project)
                shutil.rmtree(claude)
        _inside(shared, project)
        shutil.rmtree(shared)
        marker.unlink()
        return {"status": "uninstalled", "scope": scope}
    hashes = {}
    for relative in SKILL_FILES:
        _regular_file(source / relative, source)
        hashes[relative] = _sha(source / relative)
    if previous and previous["files"] != hashes and (check or not refresh):
        raise ValueError("Source changed; use --refresh to update the managed snapshot")
    claude_mode = (previous or {}).get("claude_mode", "link")
    link_warning = None
    if not check:
        if not previous or previous["files"] != hashes:
            _copy_snapshot(source, shared)
        claude.parent.mkdir(parents=True, exist_ok=True)
        if not os.path.lexists(claude):
            if copy_claude:
                claude_mode = "copy"
            else:
                try:
                    _link_directory(claude, shared)
                    claude_mode = "link"
                except (OSError, subprocess.CalledProcessError) as exc:
                    detail = getattr(exc, "stderr", None)
                    if isinstance(detail, bytes):
                        detail = detail.decode("utf-8", errors="replace")
                    link_warning = str(detail or exc).strip()
                    claude_mode = "copy"
            if claude_mode == "copy":
                _copy_snapshot(shared, claude)
        elif claude_mode == "copy" and previous and previous["files"] != hashes:
            _copy_snapshot(shared, claude)
        marker.write_text(
            json.dumps({"format": 1, "files": hashes, "claude_mode": claude_mode}, indent=2) + "\n",
            encoding="utf-8",
        )
    return {
        "status": "verified" if check else "installed",
        "scope": scope,
        "file_count": len(SKILL_FILES),
        "shared_skill": str(shared),
        "claude_skill": str(claude),
        "claude_mode": claude_mode,
        "link_fallback_reason": link_warning,
        "platforms": ["codex", "claude", "gemini", "antigravity"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Verify without modifying files")
    modes.add_argument("--refresh", action="store_true", help="Refresh unedited managed files")
    parser.add_argument("--scope", choices=["project", "user"], default="project")
    parser.add_argument("--copy-claude", "--copy", action="store_true", dest="copy_claude")
    modes.add_argument(
        "--uninstall", action="store_true", help="Remove unedited owned installation"
    )
    args = parser.parse_args()
    try:
        result = install(
            args.project_root,
            check=args.check,
            refresh=args.refresh,
            scope=args.scope,
            copy_claude=args.copy_claude,
            uninstall=args.uninstall,
        )
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Installation failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
