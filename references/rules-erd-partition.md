# Rules — ERD Decomposition & `diagram-design` Integration

This reference guides **Step 4 (Diagram)** when planning Level 1 overview and Level 2 detailed ERDs from Design IR, invoking the external [`diagram-design`](https://github.com/cathrynlavery/diagram-design) Agent Skill, verifying exported artifacts, and updating `ir.erd_diagrams`.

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

**Privacy & offline rule:** Prefer `system` font mode (no external Google Fonts `<link>`, validated with `self_check.py --offline`) when working with confidential internal schemas so no schema text or network requests leave the local environment.

**Failure handling:** If `diagram-design`, `playwright`, or Chromium is unavailable, stop PNG export and report the exact blocker. Never fabricate blank PNGs or silently substitute an unapproved renderer.

---

## 2. Two-Level ERD Decomposition & Source Fidelity

Use **Design IR** ([assets/ir.schema.json](../assets/ir.schema.json)) as the sole authoritative source for tables, columns, keys, and relationships. **Never infer foreign keys solely from similarly named columns.**

### Level 1 — System Overview (`level: 1`, `diagram_type: "er"`)

- Follow `diagram-design`'s `references/type-er.md`.
- Show business modules / subsystems and major entities plus relevant inter-module relationships.
- Omit noisy non-key column detail (all omitted detail must be covered by Level 2 ERDs).
- Split into multiple overview diagrams if domain size makes a single overview unreadable.

### Level 2 — Detailed ERDs (`level: 2`, `diagram_type: "db-schema"`)

- Follow `diagram-design`'s `references/type-db-schema.md`.
- **Group by business meaning** (domain cohesion and FK locality)—never by alphabetical order or rigid fixed table counts.
- **Adaptive decomposition:** Split dense modules based on column count, FK edge density, available DOCX page width, and text legibility rather than shrinking text until unreadable (as a readability baseline, `type-db-schema.md` targets ~5–8 focused tables per physical schema figure when columns and FK labels are dense).
- Display physical table names, relevant column names & SQL data types, and explicit `PK`, `FK`, `UQ`, `NN` chips (clearly marking composite PK/FK memberships and column-to-column FK mappings).
- Show cardinality/optionality or `ON DELETE` actions **only** when supported by the Design IR.
- **Cross-module external stubs (`stub_tables`):** When table `A` in diagram `D1` references table `B` owned by another module/diagram `D2`, render `B` in `D1` as a visually distinct **external stub** (muted dashed border, `EXTERNAL STUB` tag, table name + referenced key column(s) only) rather than duplicating `B`'s full column list. A table must never appear in both `tables` and `stub_tables` of the same diagram.
- **Complete coverage:** Every table in `ir.tables` must appear as a full table (`tables`) in at least one Level 2 ERD, and every declared FK (including cross-module and composite FKs) must be represented in at least one Level 2 ERD (`source` in `tables`, `target` in `tables` or `stub_tables`).

---

## 3. End-to-End ERD Workflow

1. Run design-stage structural QA (`python -m scripts.qa_check --ir <design_ir.json> --stage design`).
2. Plan Level 1 overview and Level 2 detailed ERDs (`ir.erd_diagrams` entries with `id`, `level`, `diagram_type`, `module`, `title`, `caption`, `tables`, `stub_tables`).
3. Project each diagram's scope via `scripts.ir_utils.project_erd_scope(ir, erd_entry)` and compute its fingerprint via `scripts.ir_utils.compute_erd_fingerprint(...)`.
4. Check `scripts.ir_utils.can_reuse_erd_artifact(erd_entry, expected_fingerprint, workspace_root=...)`: reuse ONLY when the fingerprint matches AND the existing PNG/HTML artifacts exist and validate.
5. For new or stale diagrams, author the HTML/SVG following `diagram-design` conventions (system fonts when offline/confidential).
6. Run `self_check.py [--offline]` and `verify_geometry.py`; fix every reported overlap, mask clip, or connector rule failure.
7. Explicitly export PNG via `export_png.py <src.html> <out.png> 2` (or `3` for high-DPI print).
8. Record `content_hash`, `spec_path`, and `image_path` on `ir.erd_diagrams[*]`.
9. Run Structural & Artifact QA:
   ```bash
   python -m scripts.qa_check --ir <design_ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir>
   ```
10. Perform **Semantic & Visual QA** by opening/inspecting each rendered PNG (verifying table/column names, PK/FK accuracy, composite keys, direction/cardinality, readability, crossings, clipping, and stub clarity). Record completion explicitly in `document_mapping.json` (`erd_policy.semantic_review_completed: true`) only after actual inspection.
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

1. **Structural QA (`scripts/qa_check.py --stage delivery`):** Verifies all referenced tables and stubs exist, zero full/stub overlap, 100% Level 2 full-table coverage, 100% declared FK coverage (including cross-module and composite FKs), and multi-module overview presence.
2. **Artifact QA (`scripts/qa_check.py --check-erd-artifacts`):** Verifies HTML/SVG specs and PNGs exist inside the workspace boundary, PNGs pass `Pillow` integrity verification with positive appropriate dimensions, and hashes match expected fingerprints.
3. **Semantic & Visual QA (AI Agent):** Inspects actual rendered PNGs for semantic fidelity and visual quality alongside `diagram-design`'s `self_check.py` and `verify_geometry.py`. **A valid PNG or passing geometry script never proves semantic ERD accuracy.**
