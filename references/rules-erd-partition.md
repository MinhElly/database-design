# Rules — Single Complete Overall ERD & `diagram-design` Integration

This reference guides **Step 4 (Diagram)** when producing exactly one complete overall ERD from Design IR, invoking the installed `diagram-design` skill, verifying the exported artifact, and updating `ir.erd_diagrams`.

> **Terminology Distinction:** **ERD decomposition** groups tables into readable visual diagrams by business meaning. It is unrelated to **physical database partitioning** (storage-level range/hash/list table partitions in [rules-performance.md](./rules-performance.md)).

---

## 1. Verified `diagram-design` Interface (`v2.6`)

Install once via the host's skill installer (e.g., `npx skills add cathrynlavery/diagram-design -g -y`).

The upstream skill authors self-contained `.html` files with inline `<svg>` following its design system (`references/type-er.md`, `references/type-db-schema.md`, `references/style-guide.md`, `references/export.md`) and ships these verified CLI utilities inside `<diagram-design-dir>/scripts/`:

| Script | Verified CLI Interface | Purpose & Prerequisites |
| :--- | :--- | :--- |
| `self_check.py` | `python <skill-dir>/scripts/self_check.py [--offline] <file.html>` | Accessible-SVG contract, single-file safety, viewBox bounds, text width budget. Use `--offline` for system-font local diagrams (zero network requests). |
| `verify_geometry.py` | `python <skill-dir>/scripts/verify_geometry.py <file.html>` | Checks node overlaps, label-mask clipping, orthogonal connector rules, corner clearance, fan attach spacing, stacked strokes, and box transit. |
| `export_svg.py` | `python <skill-dir>/scripts/export_svg.py [--system-fonts] <src.html> [<out.svg>]` | Extracts standalone SVG with carried CSS, namespaced defs IDs, and RGBA normalization. |
| `export_png.py` | `python <skill-dir>/scripts/export_png.py <src.html> <out.png> [scale]` | Rasterizes the first `<svg>` via Playwright Chromium (`scale` in `1..4`, default `2`, transparent background). Requires Python `playwright` + Chromium browser binary. |

**Template style and geometry:** This workflow already has a standing user choice: use the supplied Word template's colors. Inspect `visual_style` from `build_docx.py inspect` (Part 2 header fills, text and borders); construct a readable matching profile and record its template hash in `ir.brand_profile`. Do not ask diagram-design's default-skin onboarding question or silently switch to its default palette. Use system fonts with template-compatible families. Keep the ERD page the same size/orientation/margins as surrounding template pages; fit the complete model proportionally, with a zoomable full-resolution artifact. Never create foldout sections or enlarge pages for readability without prior explicit template-change approval.

**Privacy & offline rule:** Prefer `system` font mode (no external Google Fonts `<link>`, validated with `self_check.py --offline`) for internal schemas.

**Failure handling:** If `diagram-design`, `playwright`, or Chromium is unavailable, stop PNG export and report the exact blocker. Never fabricate blank PNGs or silently substitute an unapproved renderer.

---

## 2. One Overall Diagram & Source Fidelity

Use **Design IR** ([assets/ir.schema.json](../assets/ir.schema.json)) as the sole authoritative source for tables, columns, keys, and relationships. **Never infer foreign keys solely from similarly named columns.**

- Use exactly one `ir.erd_diagrams` entry with `level: 1`, `diagram_type: "db-schema"`, all `table_key` values in `tables`, and `stub_tables: []`. The level denotes overall scope; it does **not** permit hiding field detail.
- Follow `diagram-design`'s `references/type-db-schema.md` for table/field rendering. The one-diagram contract here takes precedence over generic recommendations to split dense schemas.
- Render every table/field with the final SQL type and bounds chosen during design. Use shared `format_data_type` / `data_type_with_length`; do not show artificial length annotations for native UUID, integers, BOOLEAN, DATE or TEXT. Resolve bounded types before drawing, with rationale preserved in the IR.
- Show explicit `PK` and `FK` markers and composite key membership/order. Render every declared FK as a source-field to target-field relationship, including cross-module and composite mappings. Do not infer missing relationships from names.
- Every FK must clearly show the source/target fields and cardinality/optionality from designed keys/nullability and supplied relationship semantics. Use crow's-foot/one/optional endpoint markers and a legend; separate multiple edges and label their roles (sender/receiver, avatar/cover, parent/child) where needed. `project_erd_scope` exposes relationship multiplicity derived from keys/nullability; do not label a mandatory parent-to-child relationship without supporting semantics. SQL referential actions may be omitted when undecided; never replace cardinality with an unexplained arrow.
- Arrange by FK/domain locality with spaced, non-stacked orthogonal routes and distinct ports. Keep all fields in one canvas; fit within unchanged template page dimensions. The document may require zoom to read a dense full model. Report that honestly; it is not permission to enlarge the page, omit fields or add detail diagrams.
- Embed the overall ERD once in Part 2; do not add figures in excluded Parts 3–7.

---

## 3. End-to-End ERD Workflow

1. Run design-stage structural QA (`<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <design_ir.json> --stage design`).
2. Plan the single complete overall ERD (`id`, `level: 1`, `diagram_type: "db-schema"`, `title`, `caption`, all `tables`, `stub_tables: []`). Replace legacy multi-diagram plans in Update Mode.
3. Project each diagram's scope via `scripts.ir_utils.project_erd_scope(ir, erd_entry)` and compute its fingerprint via `scripts.ir_utils.compute_erd_fingerprint(...)`.
4. Check `scripts.ir_utils.can_reuse_erd_artifact(erd_entry, expected_fingerprint, workspace_root=...)`: reuse ONLY when the fingerprint matches AND the existing PNG/HTML artifacts exist and validate.
5. For new or stale diagrams, author the HTML/SVG following `diagram-design` conventions (system fonts when offline/confidential).
6. Run `self_check.py [--offline]` and `verify_geometry.py`; fix every reported overlap, mask clip, or connector rule failure.
7. Explicitly export PNG via `export_png.py <src.html> <out.png> 2` (or `3` for high-DPI print).
8. Record `content_hash`, `spec_path`, and `image_path` on `ir.erd_diagrams[*]`.
9. Run Structural & Artifact QA:
   ```bash
   <python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <design_ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir>
   ```
10. Perform **Semantic & Visual QA** on the PNG: compare all fields/types/bounds, PK/FK/composite mappings and every relationship's endpoints, role, cardinality and optionality. Check template palette, routing/crossings and clipping. Inspect unchanged-page DOCX placement and full-resolution readability; disclose any zoom need. Record `erd_policy.semantic_review_completed: true` only after actual inspection.
11. Embed verified PNGs into the internal DOCX template copy via `scripts/build_docx.py` (see [doc-structure.md](./doc-structure.md)).

---

## 4. Content Hashing & Reuse Rules

A diagram fingerprint (`scripts.ir_utils.compute_erd_fingerprint`) hashes:
- Diagram identity/scope (`id`, `level`, `diagram_type`, `module`, `title`, `caption`).
- Projected IR definitions (tables, columns, types, PK/FK/composite constraints, indexes, and stub key columns).
- Active `brand_profile` and `layout_config` (font source, preset, export scale).
- Installed `renderer_version` (e.g., `"diagram-design@2.6"`).

An unchanged Design IR alone is **not** sufficient to reuse an image if branding, layout config, or renderer version changed, or if the PNG is missing or corrupted.

---

## 5. Three-Layer ERD QA

1. **Structural QA (`scripts/qa_check.py --stage delivery`):** Requires exactly one overall Level 1 `db-schema` entry without stubs, all full tables, and every declared FK in its scope. Design-stage checks still allow legacy multi-diagram metadata for baseline reconstruction. The projection supplies every field and its type bounds; actual rendered field/key/relationship fidelity requires semantic inspection.
2. **Artifact QA (`scripts/qa_check.py --check-erd-artifacts`):** Verifies HTML/SVG specs and PNGs exist inside the workspace boundary, PNGs pass `Pillow` integrity verification with positive appropriate dimensions, and hashes match expected fingerprints.
3. **Semantic & Visual QA (AI Agent):** Inspects actual rendered PNGs for semantic fidelity and visual quality alongside `diagram-design`'s `self_check.py` and `verify_geometry.py`. **A valid PNG or passing geometry script never proves semantic ERD accuracy.**
