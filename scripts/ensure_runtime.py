"""Zero-config Python runtime resolver and lazy venv bootstrapper.

Uses only the Python standard library so Agents can automatically prepare
runtime dependencies (jsonschema, openpyxl, python-docx, Pillow) on first run
after a 1-command `npx skills add` install, without requiring end users to run
`pip install` manually or mutating the installed Skill directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import venv
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS_PATH = SKILL_ROOT / "requirements.txt"
REQUIRED_IMPORTS: tuple[tuple[str, str], ...] = (
    ("jsonschema", "jsonschema"),
    ("openpyxl", "openpyxl"),
    ("docx", "python-docx"),
    ("PIL", "Pillow"),
)


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _default_venv_dir() -> Path:
    """Return an isolated user-cache venv path outside Git and outside the Skill directory."""
    req_hash = hashlib.sha256(REQUIREMENTS_PATH.read_bytes()).hexdigest()[:12]
    ver = f"py{sys.version_info.major}{sys.version_info.minor}"
    base = (
        Path(os.environ["LOCALAPPDATA"])
        if os.name == "nt" and os.environ.get("LOCALAPPDATA")
        else Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    )
    return base / "database-design-skill" / f"venv-{ver}-{req_hash}"


def _missing_modules_in_current_process() -> list[str]:
    import importlib.util

    missing: list[str] = []
    for mod, pkg in REQUIRED_IMPORTS:
        if importlib.util.find_spec(mod) is None:
            missing.append(pkg)
    return missing


def _missing_modules_in_interpreter(python_exe: Path) -> list[str]:
    if not python_exe.is_file():
        return [pkg for _, pkg in REQUIRED_IMPORTS]
    probe = (
        "import importlib.util, json; "
        f"mods = {list(REQUIRED_IMPORTS)!r}; "
        "print(json.dumps([pkg for mod, pkg in mods if importlib.util.find_spec(mod) is None]))"
    )
    proc = subprocess.run(
        [str(python_exe), "-c", probe],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        return [pkg for _, pkg in REQUIRED_IMPORTS]
    try:
        return list(json.loads(proc.stdout.strip()))
    except ValueError:
        return [pkg for _, pkg in REQUIRED_IMPORTS]


def ensure_runtime(
    *,
    venv_dir: Path | None = None,
    check_only: bool = False,
    prefer_venv: bool = False,
) -> dict[str, object]:
    """Resolve a Python 3.10+ interpreter with all runtime dependencies installed."""
    if sys.version_info < (3, 10):  # noqa: UP036
        raise RuntimeError(
            f"Python 3.10+ is required; found {sys.version_info.major}.{sys.version_info.minor}."
        )
    if not REQUIREMENTS_PATH.is_file():
        raise FileNotFoundError(f"Skill requirements.txt missing: {REQUIREMENTS_PATH}")

    current_missing = _missing_modules_in_current_process()
    if not prefer_venv and not current_missing:
        return {
            "status": "ready",
            "python": str(Path(sys.executable).resolve()),
            "bootstrapped": False,
            "venv_dir": None,
            "missing": [],
        }

    target_venv = (venv_dir or _default_venv_dir()).resolve()
    venv_py = _venv_python(target_venv)
    venv_missing = _missing_modules_in_interpreter(venv_py)
    if not venv_missing:
        return {
            "status": "ready",
            "python": str(venv_py),
            "bootstrapped": False,
            "venv_dir": str(target_venv),
            "missing": [],
        }

    if check_only:
        return {
            "status": "missing_dependencies",
            "python": str(Path(sys.executable).resolve()),
            "bootstrapped": False,
            "venv_dir": str(target_venv),
            "missing": current_missing if not prefer_venv else venv_missing,
        }

    target_venv.parent.mkdir(parents=True, exist_ok=True)
    if not venv_py.is_file():
        venv.EnvBuilder(with_pip=True).create(target_venv)

    install_proc = subprocess.run(
        [
            str(venv_py),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-q",
            "-r",
            str(REQUIREMENTS_PATH),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if install_proc.returncode != 0:
        detail = (install_proc.stderr or install_proc.stdout).strip()
        raise RuntimeError(
            "Failed to install Python runtime dependencies automatically. "
            f"Install manually via `{venv_py} -m pip install -r \"{REQUIREMENTS_PATH}\"`. "
            f"Details: {detail}"
        )

    remaining = _missing_modules_in_interpreter(venv_py)
    if remaining:
        raise RuntimeError(f"Dependencies still missing after bootstrap: {', '.join(remaining)}")

    return {
        "status": "bootstrapped",
        "python": str(venv_py),
        "bootstrapped": True,
        "venv_dir": str(target_venv),
        "missing": [],
    }


def _resolve_script(name: str) -> Path:
    scripts_dir = (SKILL_ROOT / "scripts").resolve()
    candidate = (scripts_dir / name).resolve()
    if not candidate.is_relative_to(scripts_dir) or not candidate.is_file():
        raise ValueError(f"Unknown bundled script: {name}")
    return candidate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--venv-dir",
        type=Path,
        default=None,
        help="Optional isolated venv directory outside Git (defaults to user cache).",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Check runtime readiness without creating a venv or installing packages.",
    )
    parser.add_argument(
        "--exec",
        dest="exec_script",
        metavar="SCRIPT",
        help=(
            "Ensure runtime dependencies, then run a bundled script from scripts/ with extra args."
        ),
    )
    parser.add_argument(
        "script_args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded to --exec script (prefix with -- if needed).",
    )
    args = parser.parse_args(argv)

    try:
        result = ensure_runtime(venv_dir=args.venv_dir, check_only=args.check_only)
    except (OSError, RuntimeError, ValueError) as exc:
        print(
            json.dumps({"error": "RUNTIME-BOOTSTRAP", "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    if args.exec_script:
        if result["status"] != "ready" and result["status"] != "bootstrapped":
            print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
            return 1
        try:
            script_path = _resolve_script(args.exec_script)
        except ValueError as exc:
            print(
                json.dumps({"error": "RUNTIME-SCRIPT", "message": str(exc)}, ensure_ascii=False),
                file=sys.stderr,
            )
            return 1
        forwarded = list(args.script_args)
        if forwarded and forwarded[0] == "--":
            forwarded = forwarded[1:]
        proc = subprocess.run([str(result["python"]), str(script_path), *forwarded], check=False)
        return proc.returncode

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in {"ready", "bootstrapped"} else 1


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
