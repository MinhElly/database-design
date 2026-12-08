"""Portable manifest contract from https://agentskills.io/specification.

The bundled skill-creator quick_validate currently omits compatibility from its
allowlist. Keep the standard field and validate it here instead of editing the
global validator or hiding it inside metadata.
"""

import re
from pathlib import Path

import jsonschema
import yaml

from install_skill import SKILL_FILES


def test_distributed_manifest_follows_agent_skills_frontmatter_contract():
    root = Path(__file__).resolve().parent.parent
    content = (root / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---", content, re.S)
    assert match
    frontmatter = yaml.safe_load(match[1])
    jsonschema.validate(
        frontmatter,
        {
            "type": "object",
            "required": ["name", "description"],
            "additionalProperties": False,
            "properties": {
                "name": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 64,
                    "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$",
                },
                "description": {"type": "string", "minLength": 1, "maxLength": 1024},
                "compatibility": {"type": "string", "minLength": 1, "maxLength": 500},
                "license": {"type": "string"},
                "allowed-tools": {"type": "string"},
                "metadata": {"type": "object", "additionalProperties": {"type": "string"}},
            },
        },
    )
    assert frontmatter["name"] == root.name
    for link in re.findall(r"\]\(([^)]+)\)", content[match.end() :]):
        assert (root / link).is_file()
        assert link in SKILL_FILES
