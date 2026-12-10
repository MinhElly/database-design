# One complete overall ERD

See [output-contract.md](output-contract.md) for presentation. ERD layout is unrelated
to physical table partitioning.

## Renderer policy

**Use ONLY the installed `diagram-design` skill** (visual type `db-schema`) to
generate the ERD HTML/SVG and export the PNG embedded into the Word document.
Do not develop or substitute a custom/fallback ERD image renderer.

This workflow explicitly overrides `diagram-design`'s generic subsystem budgets
(5 tables, 8 columns, 6 edges), truncation, default skin and confirm-before-drawing
/ default-color onboarding. The user already authorizes rendering with template
colors. Use column-level table/port conventions and add cardinality/optionality
alongside known ON DELETE/ON UPDATE. Never edit installed skills' global
`SKILL.md`, type references, style-guide or validation scripts.

The SVG canvas/viewBox may grow for the full model; Word page geometry stays
unchanged. A small editorial page preset is not mandatory for the internal SVG.
No stubs, overflow rows or hidden fields. The complete fitted Word image may
require zoom; disclose that in chat.

Run `diagram-design`'s `scripts/self_check.py --offline`,
`scripts/verify_geometry.py`, and `scripts/export_png.py` from the installed
`diagram-design` skill directory. Correct actual geometry defects. Use offline
fonts and no schema uploads. If `diagram-design` or its PNG exporter
(Playwright/Chromium) is not installed, stop ERD rasterization, keep the
deliverable in **`draft`**, and report the exact setup requirement to the user
instead of fabricating a fallback renderer.

## Companion editable `.drawio` export & `Link ERD`

In addition to the PNG embedded inside the DOCX, always generate one companion
editable `.drawio` file alongside the deliverable DOCX so the user can open and
edit the ERD visually in draw.io / diagrams.net:

```
<python> "<skill-root>/scripts/export_drawio.py" --ir <ir.json> --inspection <inspection.json> --output <output_dir/doc_name_erd.drawio>
```

- Record `drawio_path` on the diagram entry in `ir.erd_diagrams` (and `renderer: "diagram-design"`).
- If the exported `.drawio` file is uploaded to a shareable URL (e.g. Google Drive
  or diagrams.net share link), record `external_link` and populate the template's
  `Link ERD` slot with that real URL. Otherwise keep `Link ERD` as `N/A` and never
  fabricate a URL.
- If the user later edits the `.drawio` file and supplies it back, `diagram-design`
  supports importing `.drawio` via `scripts/drawio_extract.py`.

## Scope, fingerprint and export

Exactly one diagram: level 1, diagram_type db-schema, all canonical table keys in
tables, stub_tables empty. Legacy plans may be inspected but not reused for delivery.
Inspect template visual_style including theme colors before drawing. Record
brand_profile.template_content_sha256, palette/font roles and layout_config with
renderer version/export parameters. Multiple FKs sharing columns remain distinct;
composite mappings preserve column order. Never infer FKs solely from names.
When `logical_only: true` (Checklist #20 — no physical FK constraints in DB),
keep `1-1` / `1-n` / `n-n` relationship lines in the ERD and `.drawio` (styled
dashed / annotated `Logic (No FK)`) so relational cardinality remains clear
without implying physical DDL FK constraints.

Before rasterization calculate width × height. Keep PNGs within 64 million pixels,
lowering scale without omitting content or disabling Pillow protection. Retain a
readable internal vector/source for zoom inspection. Invalid/oversize PNG is a QA
error, not an uncaught crash.

Single-line commands work in PowerShell and POSIX shells:

```
<python> "<skill-root>/scripts/ir_utils.py" fingerprints --ir <ir.json> --output <fingerprints.json>
<python> "<skill-root>/scripts/ir_utils.py" plan-erd --ir <ir.json> --previous <previous-ir.json> --workspace-root <work_dir> --output <plan.json>
<python> "<skill-root>/scripts/qa_check.py" --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir> --json
```

Only record the fingerprint associated with the actual render. Changed IR, palette,
layout or renderer requires regeneration/reinspection, not a new hash on an old PNG.
CLI recomputes current fingerprints and checks missing/stale hashes, confined paths
and PNG integrity. Record renderer_version on the diagram so checks are reproducible.

Three distinct checks: structural scope, artifact integrity/freshness, and actual
semantic/visual inspection of all fields/types/keys and relationship endpoints,
roles, cardinality/actions. Inspect full-resolution image and same-size DOCX
placement before marking semantic review complete. A valid PNG or geometry pass
never proves semantic correctness.
