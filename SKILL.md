---
name: database-design
description: >-
  Design relational databases and create or update Database Design
  Specifications (TKCSDL / Thiết kế Cơ sở Dữ liệu) in DOCX using a mandatory
  internal Word template, multi-sheet Input CSDL Excel workbook, optional UI
  mockups, and optional previous TKCSDL DOCX versions. Use when asked to
  design or audit 3NF schemas, recommend context-aware indexes or partitions,
  generate ERDs with diagram-design, or produce/update TKCSDL documents.
metadata:
  version: "1.0.0-rc.1"
  ir_schema_version: "1.1.0"
  domain: database-architecture
  spec: agentskills.io/specification
  compatibility: >-
    Requires Python 3.10+ (jsonschema, openpyxl, python-docx, Pillow). External
    diagram-design skill (with Playwright/Chromium for PNG export) is required
    for ERD rendering.
---

# Database Design (TKCSDL)

AI-first Skill for designing relational databases and generating (**Create Mode**) or updating (**Update Mode**) **Database Design Specifications (TKCSDL)** in DOCX format.

Manage all intermediate artifacts (Raw Input JSON, Design IR, diff reports, ERD files, document mappings, QA reports) automatically in a local working folder outside Git—never ask the end user to hand-author JSON contracts or run scripts manually.

## 1. Inputs & Mode Selection

- **Create Mode (new TKCSDL):** Input CSDL Excel workbook (`.xlsx`/`.xlsm`) or structured business spec + mandatory runtime internal DOCX template.
- **Update Mode (existing TKCSDL):** Previous TKCSDL `.docx` (with or without previous Design IR) + updated schema input + mandatory runtime internal DOCX template + confirmed input scope (`full`, `partial`, or `unknown`).
- **Optional:** UI mockups, target DBMS & version, workload/volume/retention/naming standards, brand profile ([assets/brand-profile.example.json](assets/brand-profile.example.json)).

Treat the workbooks as BA requirements, not a completed physical schema. The Skill must design the missing technical details: suitable types and bounds, PK/FK/unique constraints, indexes, and a justified partitioning decision. Use business meaning, relationships and expected access paths; record each technical choice and its rationale in the IR as `proposed` or `inferred` rather than presenting it as a BA-supplied fact. Missing technical input is a design task, not a reason to fill the document with `chưa cấp`. See [rules-performance.md](references/rules-performance.md).

If no DBMS is specified, select and explain a suitable design target from the available project context, mark that selection `proposed`, and report it in chat. Ask only when an unresolved business or compatibility decision materially changes the design. Do not claim human approval of a proposed target. Keep unknown organizational metadata separate from technical design.

Stop before document generation if the internal DOCX template is missing or incompatible. **Template edits require the user's approval:** first prepare a concrete list/preview of the proposed template changes and why they are needed; ask for approval before changing any template asset or its page geometry. Ordinary population of a document copy within the existing template is authorized by the document request.

### TKCSDL output conventions

Apply these conventions to generated and updated TKCSDL documents unless the user explicitly changes them:

- **Cover / first page:** Do not add draft labels or watermarks. Reserve `chưa cấp` for genuinely unknown organizational metadata such as system name, document code, customer and sign-off details; never invent people or approval details. Do not use it in place of making technical design decisions.
- **Change log:** Populate the existing change-log table. For a new document, use `Tạo mới` as the location and description, `A` as the change type, and `N/A` for origin, old version and an unsupplied new version; do not put a version number in the description. Use the actual operation date in the user's timezone, not an invented approval date. On update, preserve all old rows and append a row with location `Chỉnh sửa`, type `M`, and one bullet per actual change, e.g. `Bảng member thêm trường decision_date: ngày quyết định`. Use confirmed versions when available; otherwise `N/A`. A workbook's version is not automatically the Word document version.
- **Document scope:** Develop only **Part 2** of the supplied template. Retain the headings/numbering of Parts **3, 4, 5, 6, 7**, with only `N/A` as their content; clear sample or previous body content there. Preserve the cover and template structure; do not expand Part 1 with new analysis. These are document part numbers, **not** the workflow step numbers below: still run validation, diagram, document, and review steps.
- **One ERD:** Produce exactly one overall `level: 1`, `diagram_type: "db-schema"` ERD with all tables/fields, final designed SQL types and bounds, PK/FK markers and every column-to-column relationship. Use the **Word template's colors**, not diagram-design's default skin; inspect the template before drawing and record the palette's template hash. This is the user's standing style choice, so do not ask the default-color onboarding question. Use distinct endpoints with cardinality/optionality and role labels where multiple relationships would be ambiguous. Keep the ERD page the same size/orientation as the template's other pages; fit the image proportionally within its margins. Never add a foldout or enlarge a page for legibility without approved template changes. Keep an inspectable full-resolution artifact for zooming; dense content is not permission to omit fields or change page size.
- **Triggers:** Show only confirmed trigger definitions. If none is settled, or the definition remains uncertain, write exactly `N/A`; keep proposals/uncertainties in QA artifacts.
- **Table details:** Do not add source/workbook citations or design-assumption paragraphs above each table. Keep traceability and rationale in the IR/QA report and summarize sources and important assumptions in chat.
- **Constraints:** PK cells contain only ordered field names; FK cells contain only ordered `source -> target.column` mappings. If a table has no FK, leave its FK value empty. Do not print raw SQL constraint statements (`UNIQUE (...)`, `CHECK (...)`, DDL), constraint names, or combined SQL summaries under tables. Display single-field uniqueness in the Unique column, domain/business rules in the relevant field description, and necessary composite rules in concise prose in the existing Constraint location. Do not add a redundant UNIQUE for an existing PK. Preserve machine-readable constraints in the IR for QA.
- **Columns:** Use `$derived.data_type_with_length` with the bounds selected by the designer. Fixed-size/native types such as UUID, INT, BIGINT, BOOLEAN, DATE and TEXT do not need artificial length annotations. Resolve VARCHAR bounds and DECIMAL precision/scale as design decisions, with rationale in the IR. In Nullable, use `$derived.nullable_flag`: print **N only when BA input explicitly states required/NOT NULL** (`input_required: true`); otherwise leave the cell empty, never Y. Keep physical `nullable` separate, so a designed PK can be NOT NULL without falsely attributing that requirement to BA. Unique is X for a designed single-column unique constraint and empty otherwise; composite membership does not imply each field is individually unique.
- **Index table:** Populate only actual, justified index entries. With no index proposal/definition, keep the table and headers and clear all data cells, including row numbering. Do not insert `N/A`, `chưa cấp`, or explanatory rows there.

Use `N/A` for excluded parts, unsettled triggers and non-applicable change-log values. Empty FK, Nullable and false/unknown Unique cells and empty index rows stay empty. Technical design assumptions belong in the IR and delivery explanation, not repeated missing-value markers in the document.

## 2. Non-Negotiable Principles

- **Internal template only:** Populate a copy; never overwrite a source template/previous document or add unauthorized sections. Any template revision requires explicit user approval of concrete proposed changes.
- **Fact vs inference:** Excel and confirmed specs are primary sources; UI mockup fields and AI proposals must be marked `inferred` or `proposed` (`needs_confirmation: true`).
- **Semantic honesty:** Design and analyze candidate keys and functional dependencies from business meaning, while distinguishing assumptions from supplied facts. Never present structural QA as proof of 3NF or infer FKs solely from similar names; use ownership, lifecycle, relationship descriptions and key semantics. An unresolved business dependency requires a targeted question, not abandonment of technical design.
- **Safe updates:** Absence from `partial` or `unknown` input never implies deletion. Destructive changes require explicit external approval evidence (`approved_by` / `approval_reference`), not an AI-set flag. Preserve unaffected design elements and manually maintained document content.
- **Honest reporting:** Never fabricate missing formula caches, ERD PNGs, or visual QA passes. Always distinguish `checked_artifacts` from `not_checked`.

## 3. Unified Workflow (Create & Update Modes)

Use [assets/ir.schema.json](assets/ir.schema.json) as the shared Design IR. **Load each reference file progressively only when its step applies.** Execute bundled CLI scripts directly via `<python-interpreter> "<skill-root>/scripts/<script>.py" ...` (resolve `<python-interpreter>` to Python 3.10+ with runtime deps and `<skill-root>` to this Skill directory; keep the user's project as CWD).

### Step 1 — Understand

1. Inspect supplied input files and determine **Create Mode** vs **Update Mode**.
2. Extract Excel workbooks deterministically into Raw Input JSON with `scripts/parse_input.py`.
3. Read [references/input-schema.md](references/input-schema.md) to interpret sheets, headers, formulas, and optional UI mockups without fabricating missing values.
4. For **Update Mode**, read [references/update-mode.md](references/update-mode.md): inspect the previous DOCX (`scripts/build_docx.py inspect`), verify or reconstruct the baseline IR, confirm input scope, and run `scripts/diff_ir.py`.

### Step 2 — Design

1. Read [references/rules-3nf.md](references/rules-3nf.md) and [references/rules-performance.md](references/rules-performance.md).
2. Design entities, attributes, keys, type bounds and constraints for Part 2. Analyze candidate keys/FDs and design indexes from supplied or reasonably inferred use cases; record assumed access paths rather than demanding BA provide tuning details. Assess partitioning explicitly (use `not needed` with rationale when justified; do not partition automatically). Read missing technical details as design responsibility, not missing business facts. Do not generate content in Parts 3–7.
3. In Update Mode, merge approved changes into the complete Updated IR while preserving unaffected tables, notes, and approved decisions.

### Step 3 — Validate

1. Write the Design IR conforming to [assets/ir.schema.json](assets/ir.schema.json) with source traceability (`sources`) and `confirmation_status`.
2. Run deterministic structural QA: `<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <ir.json> --stage design`.
3. Resolve blocking structural errors and record remaining uncertainties in `ir.findings`.

### Step 4 — Diagram

1. Read [references/rules-erd-partition.md](references/rules-erd-partition.md).
2. Plan one complete overall ERD as specified above; reuse its artifact only when the full schema fingerprint and artifact checks pass (`diff_ir.plan_selective_erd_updates` in Update Mode). Replace legacy multi-diagram plans with the single overall plan.
3. Invoke `diagram-design` with the template-derived palette, existing page preset, full designed types/bounds and clear relationship endpoints/cardinality. Use offline fonts for confidential schemas. Run `self_check.py` and `verify_geometry.py`, export PNG, and inspect both the full-resolution model and its same-size DOCX placement. Report zoom needs without changing page geometry.
4. Update `ir.erd_diagrams` and run `<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir>`. Report exact blockers if `diagram-design` or Playwright is unavailable.

### Step 5 — Document

1. Read [references/doc-structure.md](references/doc-structure.md).
2. Inspect the template (`scripts/build_docx.py inspect`), including `visual_style`. Map metadata, change log and Part 2 plus explicit N/A operations for Parts 3–7. Do not map source/assumption notes above tables or raw constraint SQL below them. Request approval before any needed template change; do not move content to excluded parts to satisfy QA.
3. Populate a copy via `scripts/build_docx.py build` (passing `--previous-docx` and `update_context` in Update Mode to preserve manual content and append revision history without copying prior approvals).

### Step 6 — Review & Deliver

1. Review IR structural QA, ERD artifact/visual QA, and `scripts/build_docx.py` Document QA. If Microsoft Word or LibreOffice is available locally, render and inspect actual pages; otherwise report visual DOCX layout and TOC/pagination as unverified.
2. Deliver the populated DOCX copy, concise design/change summary, unresolved questions, and explicit status:
   - **`draft`** when blockers, destructive changes without approval, an incomplete baseline, pending ERD/semantic review, a still-unknown DBMS, or unresolved mappings remain. A reasoned proposed technical design is not itself a blocker; report it as a proposal for review. Never stamp draft on the first page.
   - **`ready_for_review`** only when all automated and semantic gates pass (never equate with human-approved final sign-off).
