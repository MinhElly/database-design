---
name: database-design
description: >-
  Design relational databases and create or update Database Design
  Specifications (TKCSDL / Thiết kế Cơ sở Dữ liệu) in DOCX using a mandatory
  internal Word template, multi-sheet Input CSDL Excel workbook, optional UI
  mockups, and optional previous TKCSDL DOCX versions. Use when asked to
  design or audit 3NF schemas, recommend context-aware indexes or partitions,
  generate ERDs with diagram-design, or produce/update TKCSDL documents.
compatibility: >-
  Requires Python 3.10+ (jsonschema, openpyxl, python-docx, Pillow). External
  diagram-design skill (with Playwright/Chromium for PNG export) is required
  for ERD rendering.
metadata:
  version: "1.0.0-rc.1"
  ir_schema_version: "1.1.0"
  domain: database-architecture
  spec: agentskills.io/specification
---

# Database Design (TKCSDL)

AI-first Skill for designing relational databases and generating (**Create Mode**) or updating (**Update Mode**) **Database Design Specifications (TKCSDL)** in DOCX format.

Manage all intermediate artifacts (Raw Input JSON, Design IR, diff reports, ERD files, document mappings, QA reports) automatically in a local working folder outside Git—never ask the end user to hand-author JSON contracts or run scripts manually.

## 1. Inputs & Mode Selection

- **Create Mode (new TKCSDL):** Input CSDL Excel workbook (`.xlsx`/`.xlsm`) or structured business spec + mandatory runtime internal DOCX template.
- **Update Mode (existing TKCSDL):** Previous TKCSDL `.docx` (with or without previous Design IR) + updated schema input + mandatory runtime internal DOCX template + confirmed input scope (`full`, `partial`, or `unknown`).
- **Optional:** UI mockups, target DBMS & version, workload/volume/retention/naming standards, brand profile ([assets/brand-profile.example.json](assets/brand-profile.example.json)).

Stop before document generation if the internal DOCX template is missing or incompatible. If DBMS or workload context is missing, continue logical design, keep unknown fields explicitly unknown, and mark physical choices `pending_confirmation`.

## 2. Non-Negotiable Principles

- **Internal template only:** Never generate a generic replacement template, never overwrite source templates or previous documents, and never silently add unauthorized sections.
- **Fact vs inference:** Excel and confirmed specs are primary sources; UI mockup fields and AI proposals must be marked `inferred` or `proposed` (`needs_confirmation: true`).
- **Semantic honesty:** Never present naming heuristics or structural QA as proof of 3NF without confirmed functional dependencies; never infer FKs solely from similar column names; keep ERD decomposition distinct from physical table partitioning.
- **Safe updates:** Absence from `partial` or `unknown` input never implies deletion. Destructive changes require explicit external approval evidence (`approved_by` / `approval_reference`), not an AI-set flag. Preserve unaffected design elements and manually maintained document content.
- **Honest reporting:** Never fabricate missing formula caches, ERD PNGs, or visual QA passes. Always distinguish `checked_artifacts` from `not_checked`.

## 3. Unified Workflow (Create & Update Modes)

Use [assets/ir.schema.json](assets/ir.schema.json) as the shared Design IR. **Load each reference file progressively only when its step applies.**

### Step 1 — Understand

1. Inspect supplied input files and determine **Create Mode** vs **Update Mode**.
2. Extract Excel workbooks deterministically into Raw Input JSON with `scripts/parse_input.py`.
3. Read [references/input-schema.md](references/input-schema.md) to interpret sheets, headers, formulas, and optional UI mockups without fabricating missing values.
4. For **Update Mode**, read [references/update-mode.md](references/update-mode.md): inspect the previous DOCX (`scripts/build_docx.py inspect`), verify or reconstruct the baseline IR, confirm input scope, and run `scripts/diff_ir.py`.

### Step 2 — Design

1. Read [references/rules-3nf.md](references/rules-3nf.md) and [references/rules-performance.md](references/rules-performance.md).
2. Design entities, attributes, keys, constraints, functional dependencies, justified denormalization exceptions, and context-aware indexes/partitions respecting target DBMS, workload, retention, and naming conventions.
3. In Update Mode, merge approved changes into the complete Updated IR while preserving unaffected tables, notes, and approved decisions.

### Step 3 — Validate

1. Write the Design IR conforming to [assets/ir.schema.json](assets/ir.schema.json) with source traceability (`sources`) and `confirmation_status`.
2. Run deterministic structural QA: `python -m scripts.qa_check --ir <ir.json> --stage design`.
3. Resolve blocking structural errors and record remaining uncertainties in `ir.findings`.

### Step 4 — Diagram

1. Read [references/rules-erd-partition.md](references/rules-erd-partition.md).
2. Plan Level 1 overview and Level 2 detailed ERDs (with cross-module external stubs); reuse unchanged artifacts via `scripts/ir_utils.py` fingerprinting (`diff_ir.plan_selective_erd_updates` in Update Mode).
3. Invoke the installed `diagram-design` skill directly (offline system fonts for confidential schemas), run upstream `self_check.py` & `verify_geometry.py`, export PNGs via `export_png.py`, and visually inspect rendered PNGs.
4. Update `ir.erd_diagrams` and run `python -m scripts.qa_check --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir>`. Report exact blockers if `diagram-design` or Playwright is unavailable.

### Step 5 — Document

1. Read [references/doc-structure.md](references/doc-structure.md).
2. Inspect the supplied internal DOCX template (`scripts/build_docx.py inspect`) and build a runtime `document_mapping.json` mapping all required IR content (recording any incompatible locations in `unresolved_mappings`).
3. Populate a copy via `scripts/build_docx.py build` (passing `--previous-docx` and `update_context` in Update Mode to preserve manual content and append revision history without copying prior approvals).

### Step 6 — Review & Deliver

1. Review IR structural QA, ERD artifact/visual QA, and `scripts/build_docx.py` Document QA. If Microsoft Word or LibreOffice is available locally, render and inspect actual pages; otherwise report visual DOCX layout and TOC/pagination as unverified.
2. Deliver the populated DOCX copy, concise design/change summary, unresolved questions, and explicit status:
   - **`draft`** whenever blocking issues, unapproved destructive changes, incomplete baseline, pending ERDs/semantic review, unknown DBMS, or unresolved mappings remain.
   - **`ready_for_review`** only when all automated and semantic gates pass (never equate with human-approved final sign-off).
