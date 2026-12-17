"""Unit tests for editable .drawio companion ERD export and diagram-design-only QA gates."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

from scripts import export_drawio, ir_utils, qa_check

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "export_drawio.py"


def _sample_ir() -> dict:
    return {
        "ir_version": "1.1.0",
        "target_dbms": "postgresql",
        "metadata": {"system_name": "HR Pilot", "version": "1.0"},
        "tables": [
            {
                "schema": "hr",
                "name": "departments",
                "module": "Core",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"name": "name", "data_type": "VARCHAR", "nullable": False},
                ],
                "constraints": {"primary_key": {"columns": ["id"]}},
            },
            {
                "schema": "hr",
                "name": "employees",
                "module": "Core",
                "columns": [
                    {"name": "id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {
                        "name": "department_id",
                        "data_type": "BIGINT",
                        "is_fk": True,
                        "nullable": False,
                        "fk_ref": {
                            "schema": "hr",
                            "table": "departments",
                            "column": "id",
                            "on_delete": "RESTRICT",
                        },
                    },
                    {"name": "email", "data_type": "VARCHAR(120)", "nullable": True},
                ],
                "constraints": {
                    "primary_key": {"columns": ["id"]},
                    "foreign_keys": [
                        {
                            "columns": ["department_id"],
                            "ref_schema": "hr",
                            "ref_table": "departments",
                            "ref_columns": ["id"],
                            "on_delete": "RESTRICT",
                        }
                    ],
                },
            },
        ],
        "erd_diagrams": [
            {
                "id": "ERD-ALL",
                "level": 1,
                "diagram_type": "db-schema",
                "title": "HR Overall",
                "tables": ["hr.departments", "hr.employees"],
                "stub_tables": [],
                "renderer": "diagram-design",
                "renderer_version": "diagram-design/2.6",
            }
        ],
    }


def test_export_drawio_emits_valid_mxfile_with_bare_types_and_fk_edges(tmp_path: Path) -> None:
    ir = _sample_ir()
    ir_path = tmp_path / "ir.json"
    inspection_path = tmp_path / "inspection.json"
    out_drawio = tmp_path / "hr_erd.drawio"

    ir_utils.save_json(ir, ir_path)
    ir_utils.save_json(
        {"visual_style": {"table_fills": ["#1B365D"], "fonts": ["Calibri"]}},
        inspection_path,
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--ir",
            str(ir_path),
            "--inspection",
            str(inspection_path),
            "--output",
            str(out_drawio),
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["table_count"] == 2
    assert summary["fk_edge_count"] == 1
    assert out_drawio.is_file()

    root = ET.parse(out_drawio).getroot()
    assert root.tag == "mxfile"
    cells = root.findall(".//mxCell")
    values = [c.attrib.get("value", "") for c in cells]
    assert "hr.departments" in values
    assert "hr.employees" in values
    assert "VARCHAR" in values
    assert "VARCHAR(chưa cấp)" not in values
    assert "VARCHAR(120)" in values
    assert "PK" in values
    assert "FK" in values

    edges = [c for c in cells if c.attrib.get("edge") == "1"]
    assert len(edges) == 1
    assert "ON DELETE RESTRICT" in edges[0].attrib.get("value", "")
    assert "ERzeroToMany" in edges[0].attrib.get("style", "")
    assert "ERmandOne" in edges[0].attrib.get("style", "")

    # Derived template brand color and font should appear on table styles.
    table_cells = [c for c in cells if "shape=table;" in c.attrib.get("style", "")]
    assert len(table_cells) == 2
    assert all("#1B365D" in c.attrib["style"] for c in table_cells)
    assert all("Calibri" in c.attrib["style"] for c in table_cells)


def test_qa_enforces_diagram_design_renderer_and_validates_drawio_artifact(tmp_path: Path) -> None:
    ir = _sample_ir()
    erd = ir["erd_diagrams"][0]

    png_path = tmp_path / "erd_overall.png"
    Image.new("RGB", (600, 400), color=(255, 255, 255)).save(png_path, format="PNG")
    spec_path = tmp_path / "erd_overall.html"
    spec_path.write_text("<html><body><svg></svg></body></html>", encoding="utf-8")
    drawio_path = tmp_path / "erd_overall.drawio"
    export_drawio.export_drawio_file(ir, drawio_path)

    erd["spec_path"] = spec_path.name
    erd["image_path"] = png_path.name
    erd["drawio_path"] = drawio_path.name
    erd["content_hash"] = ir_utils.compute_erd_fingerprint(ir, erd)

    assert qa_check.evaluate_qa(ir, stage="delivery").passed
    art_ok = qa_check.evaluate_erd_artifacts(ir, workspace_root=tmp_path)
    assert art_ok.passed
    assert "erd_drawio_artifact" in art_ok.checked_artifacts

    # Reject non-diagram-design custom/fallback renderer.
    erd["renderer"] = "custom-local-pillow"
    assert "QA-ERD-RENDERER" in {e.code for e in qa_check.evaluate_qa(ir, stage="delivery").errors}
    assert "QA-ERD-RENDERER" in {
        e.code for e in qa_check.evaluate_erd_artifacts(ir, workspace_root=tmp_path).errors
    }

    # Reject invalid XML in companion .drawio file.
    erd["renderer"] = "diagram-design"
    drawio_path.write_text("<not_mxfile />", encoding="utf-8")
    assert "QA-ERD-DRAWIO-INVALID" in {
        e.code for e in qa_check.evaluate_erd_artifacts(ir, workspace_root=tmp_path).errors
    }

    # Warn if AI inserts an inferred/proposed trigger.
    ir["tables"][0]["triggers"] = [
        {"name": "trg_inferred", "status": "inferred", "description": "Guess"}
    ]
    assert "QA-TRIGGER-INFERRED" in {w.code for w in qa_check.evaluate_qa(ir).warnings}
