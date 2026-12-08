"""Unit tests for the zero-config stdlib runtime resolver/bootstrapper."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts import ensure_runtime


def test_ensure_runtime_reports_ready_when_current_python_has_deps(tmp_path):
    result = ensure_runtime.ensure_runtime(venv_dir=tmp_path / "unused-venv")
    assert result["status"] == "ready"
    assert result["bootstrapped"] is False
    assert result["missing"] == []
    assert not (tmp_path / "unused-venv").exists()


def test_check_only_reports_missing_without_creating_venv(tmp_path, monkeypatch):
    monkeypatch.setattr(
        ensure_runtime,
        "_missing_modules_in_current_process",
        lambda: ["openpyxl", "python-docx"],
    )
    venv_dir = tmp_path / "should-not-exist"
    result = ensure_runtime.ensure_runtime(venv_dir=venv_dir, check_only=True)
    assert result["status"] == "missing_dependencies"
    assert result["missing"] == ["openpyxl", "python-docx"]
    assert not venv_dir.exists()


def test_cli_direct_and_exec_help_works_from_external_cwd(tmp_path):
    script = Path(ensure_runtime.__file__).resolve()
    probe = subprocess.run(
        [sys.executable, str(script), "--check-only"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
    payload = json.loads(probe.stdout)
    assert payload["status"] == "ready"

    exec_proc = subprocess.run(
        [sys.executable, str(script), "--exec", "qa_check.py", "--", "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert exec_proc.returncode == 0, exec_proc.stderr
    assert "--stage" in exec_proc.stdout


def test_exec_rejects_script_path_traversal(tmp_path):
    script = Path(ensure_runtime.__file__).resolve()
    proc = subprocess.run(
        [sys.executable, str(script), "--exec", "../install_skill.py"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 1
    assert json.loads(proc.stderr)["error"] == "RUNTIME-SCRIPT"
