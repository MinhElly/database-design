"""Project discovery installation, shared content and preservation safeguards."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from install_skill import SKILL_FILES, SOURCE_ROOT, _link_directory, install
from tests.test_portability import _copy_clean_skill


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "Dự án có khoảng trắng"
    path.mkdir()
    return path


def test_shared_installation_is_clean_idempotent_and_check_is_read_only(project):
    result = install(project)
    shared = Path(result["shared_skill"])
    claude = Path(result["claude_skill"])
    assert result["claude_mode"] in {"copy", "link"}
    if result["claude_mode"] == "link":
        assert claude.resolve() == shared
    assert {p.relative_to(shared).as_posix() for p in shared.rglob("*") if p.is_file()} == set(
        SKILL_FILES
    )
    before = {p: (shared / p).stat().st_mtime_ns for p in SKILL_FILES}
    assert install(project, check=True)["status"] == "verified"
    install(project)
    assert before == {p: (shared / p).stat().st_mtime_ns for p in SKILL_FILES}
    for p in SKILL_FILES:
        assert (claude / p).read_bytes() == (SOURCE_ROOT / p).read_bytes()


def test_direct_installer_cli_from_other_cwd(project, tmp_path):
    for mode in ([], ["--check"]):
        process = subprocess.run(
            [
                sys.executable,
                str(SOURCE_ROOT / "install_skill.py"),
                "--project-root",
                str(project),
                *mode,
            ],
            cwd=tmp_path,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        assert process.returncode == 0, process.stderr
        assert json.loads(process.stdout)["file_count"] == len(SKILL_FILES)


@pytest.mark.parametrize(
    "relative",
    [".agents/skills/database-design", ".claude/skills/database-design"],
)
def test_existing_foreign_installation_is_preserved(project, relative):
    existing = project / relative
    existing.mkdir(parents=True)
    note = existing / "SKILL.md"
    note.write_text("user skill", encoding="utf-8")
    with pytest.raises(ValueError):
        install(project, refresh=True)
    assert note.read_text(encoding="utf-8") == "user skill"


def test_refresh_updates_both_discovery_paths_from_one_source(project, tmp_path):
    source = _copy_clean_skill(tmp_path / "source")
    result = install(project, source_root=source)
    (source / "README.md").write_text("updated documentation", encoding="utf-8")
    with pytest.raises(ValueError, match="--refresh"):
        install(project, source_root=source, check=True)
    install(project, source_root=source, refresh=True)
    assert (Path(result["claude_skill"]) / "README.md").read_text() == "updated documentation"
    assert install(project, source_root=source, check=True)["status"] == "verified"


def test_refresh_refuses_local_edits_without_partial_update(project, tmp_path):
    source = _copy_clean_skill(tmp_path / "source")
    shared = Path(install(project, source_root=source)["shared_skill"])
    old_skill = (shared / "SKILL.md").read_bytes()
    (shared / "README.md").write_text("user edit", encoding="utf-8")
    (source / "SKILL.md").write_text("source change", encoding="utf-8")
    with pytest.raises(ValueError, match="was edited"):
        install(project, source_root=source, refresh=True)
    assert (shared / "SKILL.md").read_bytes() == old_skill
    assert (shared / "README.md").read_text() == "user edit"


@pytest.mark.parametrize("relative", [".agents", ".claude/skills/database-design"])
def test_discovery_link_escape_is_rejected(project, tmp_path, relative):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = project / relative
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        _link_directory(link, outside)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("Environment does not permit creating symlinks or NTFS junctions")
    with pytest.raises(ValueError):
        install(project)
    assert list(outside.iterdir()) == []


def test_check_missing_install_does_not_create_directories(project):
    with pytest.raises(ValueError, match="not installed"):
        install(project, check=True)
    assert list(project.iterdir()) == []


def test_unlisted_private_artifact_is_preserved_and_reported(project):
    shared = Path(install(project)["shared_skill"])
    private = shared / "private.xlsx"
    private.write_bytes(b"synthetic private sentinel")
    with pytest.raises(ValueError, match="Unlisted"):
        install(project, check=True)
    assert private.read_bytes() == b"synthetic private sentinel"


def test_corrupt_installation_marker_is_not_overwritten(project):
    shared = Path(install(project)["shared_skill"])
    marker = shared.parent / ".database-design-install.json"
    marker.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        install(project, refresh=True)
    assert marker.read_text() == "{broken"
