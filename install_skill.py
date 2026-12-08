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
    "SKILL.md", "README.md", "requirements.txt",
    "assets/README.md", "assets/ir.schema.json", "assets/brand-profile.example.json",
    "references/input-schema.md", "references/rules-3nf.md",
    "references/rules-performance.md", "references/rules-erd-partition.md",
    "references/doc-structure.md", "references/update-mode.md",
    "scripts/__init__.py", "scripts/ir_utils.py", "scripts/parse_input.py",
    "scripts/qa_check.py", "scripts/diff_ir.py", "scripts/build_docx.py",
)


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(
            getattr(path.lstat(), "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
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
    directories.add("scripts/__pycache__")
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
            [powershell, "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; New-Item -ItemType Junction "
             "-Path $env:DATABASE_DESIGN_LINK -Value $env:DATABASE_DESIGN_TARGET | Out-Null"],
            env=env, check=True, capture_output=True,
        )


def install(
    project_root: Path,
    *,
    source_root: Path = SOURCE_ROOT,
    check: bool = False,
    refresh: bool = False,
) -> dict:
    """Install/check shared files; refuse to overwrite unowned or edited installs."""
    project = project_root.resolve()
    source = source_root.resolve()
    if not project.is_dir():
        raise ValueError("Project root must be an existing directory")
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
    if os.path.lexists(claude) and (not _is_link(claude) or claude.resolve() != shared):
        raise ValueError(f"Refusing to replace an existing Claude Skill: {claude}")

    hashes = {}
    for relative in SKILL_FILES:
        _regular_file(source / relative, source)
        hashes[relative] = _sha(source / relative)
    exists = shared.exists() or marker.exists()
    if exists:
        if not shared.is_dir() or not marker.is_file():
            raise ValueError("Existing installation is not owned by this installer")
        _check_contents(shared)
        previous = json.loads(marker.read_text(encoding="utf-8"))
        if previous.get("format") != 1 or set(previous.get("files", {})) != set(SKILL_FILES):
            raise ValueError("Unrecognized installation marker")
        for relative, digest in previous["files"].items():
            installed = shared / relative
            _regular_file(installed, shared)
            if _sha(installed) != digest:
                raise ValueError(f"Installed file was edited; preserving it: {installed}")
        if previous["files"] != hashes and (check or not refresh):
            raise ValueError("Source changed; use --refresh to update the managed snapshot")
    elif check:
        raise ValueError("Skill is not installed in this project")

    if check:
        if not _is_link(claude) or not (claude / "SKILL.md").is_file():
            raise ValueError("Claude discovery link is missing or broken")
    else:
        if not exists or previous["files"] != hashes:
            for relative in SKILL_FILES:
                target = shared / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / relative, target)
            marker.write_text(
                json.dumps({"format": 1, "files": hashes}, indent=2) + "\n", encoding="utf-8",
            )
        claude.parent.mkdir(parents=True, exist_ok=True)
        if not os.path.lexists(claude):
            _link_directory(claude, shared)
        if claude.resolve() != shared or not (claude / "SKILL.md").is_file():
            raise ValueError("Claude discovery link does not resolve to the shared Skill")
    return {
        "status": "verified" if check else "installed",
        "file_count": len(SKILL_FILES),
        "shared_skill": str(shared),
        "claude_skill": str(claude),
        "platforms": ["codex", "claude", "gemini"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Verify without modifying files")
    modes.add_argument("--refresh", action="store_true", help="Refresh unedited managed files")
    args = parser.parse_args()
    try:
        result = install(args.project_root, check=args.check, refresh=args.refresh)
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
