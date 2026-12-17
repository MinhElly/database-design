---
name: database-design
description: >-
  Design relational databases from the standard Input CSDL Excel workbook and
  create or update a TKCSDL DOCX using the supplied standard internal Word
  template. Use for this internal Dev/SA workflow, including schema review,
  justified indexes/partitions and one complete ERD.
compatibility: >-
  Python 3.10+ (auto-bootstrapped via scripts/ensure_runtime.py). Requires
  installed diagram-design skill (with Playwright) for ERD PNG rendering;
  bundles scripts/export_drawio.py (.drawio companion) and
  scripts/fetch_sheet.py (Viewer-safe Google Sheets input). Word or LibreOffice
  needed for page review. Supports Codex, Claude Code, Gemini CLI, Antigravity
  and Agent Skills hosts on Windows/Linux/macOS.
metadata:
  version: "1.1.0-rc.1"
  ir_schema_version: "1.1.0"
  domain: database-architecture
---

# Database Design (TKCSDL)

Internal pilot for developers and solution architects, who review the final design.
Deliver **one completed `.docx`** plus **one companion editable `.drawio` ERD file**.
Manage JSON, mappings, ERD HTML/SVG/PNG intermediates, diffs and QA internally in a
work directory outside Git. Never ask the user to author JSON or run scripts. Read
[output-contract.md](references/output-contract.md) for the single authoritative
presentation, input ownership, scope and delivery contract.

## Preflight and inputs

- Require standard Input CSDL (`.xlsx`/`.xlsm` file **or** Google Sheets link) and
  the standard internal DOCX template at runtime. Optional mockups supplement the
  workbook. Do not replace missing inputs with generic templates/specs. Real
  corporate files are not distributed; synthetic fixtures do not prove
  compatibility with the actual standard template.
- For a Google Sheets link, run
  `<python> "<skill-root>/scripts/fetch_sheet.py"` (or ingest the downloaded
  `.xlsx` snapshot) to save a deterministic `.xlsx` snapshot, extract any
  revision history rows from the **Tổng quan / Overview** (or Revision Log) tab,
  and record `source_sheet` provenance. **Never modify or write back to the
  source Google Sheet—even when Editor access exists; always report any
  discrepancies back to the user.** Under **Viewer-only** access, Google Drive
  Version History (`revisions.list`) is unavailable; disclose that limitation
  honestly, unify with the changelog on the **Tổng quan / Overview** (or
  Revision Log) tab, write **one corresponding revision row per entry**, and
  reconcile with local snapshot hashes, previous DOCX changelog, and `diff_ir`.
- Update also needs the previous DOCX, updated input and input scope (`full`,
  `partial`, `unknown`). Ask if unclear; absence is never permission to delete.
  Read [update-mode.md](references/update-mode.md).
- Resolve the installed skill root, a writable work directory outside Git, and
  available local renderers. Run
  `<python> "<skill-root>/scripts/ensure_runtime.py"` (stdlib-only; on Windows
  locate Python 3.10+ via `py -0p` or existing virtual environments) to resolve
  an interpreter with runtime dependencies or auto-bootstrap an isolated cache
  venv on first run—never ask the user to manually run `pip install`. Run
  bundled CLI `--help` when its interface is needed.
- Pass absolute input/output paths and `--workspace-root <work_dir>` to artifact,
  build and verify commands. IR relative artifact paths resolve against that root,
  not CWD. CLI defaults use the IR/output directory; helpers default to CWD as a
  containment boundary, never unrestricted access.
- Inspect the template before mapping or drawing:
  `<python> "<skill-root>/scripts/build_docx.py" inspect --template <template.docx> --output <inspection.json>`.
  Keep source files untouched. Obtain approval for concrete template/page geometry
  changes; ordinary document population is authorized by the document request.

## Understand, design and validate

1. Extract using `parse_input.py --input <input.xlsx> --output <raw.json>` (after
   fetching a `.xlsx` snapshot via `fetch_sheet.py` when input is a Google Sheets
   link) and read [input-schema.md](references/input-schema.md). Always preserve
   raw BA input in `input_data_type`, `input_nullable`, and `input_filter` with
   source cells for traceability. Filter is an access clue, not an automatic
   index.
2. Read [rules-3nf.md](references/rules-3nf.md),
   [rules-performance.md](references/rules-performance.md), and
   [checklist-standards.md](references/checklist-standards.md). **Apply the
   internal Checklist standards (`RCHK-*`) directly during design without
   pausing to ask for user confirmation** (including aligning naming, PK
   `id UUID` / `pk_<table>_<col>`, logical FK relationships indexed via
   `idx_<col>` with `logical_fk_only: true` and no physical FK constraints,
   single-column indexes only with no indexes on `BOOLEAN`/`ENUM`/`TINYINT`/`status`,
   mandatory `status` soft-delete and 4 audit columns `created_date DATETIME`,
   `last_modified_date DATETIME`, `created_by VARCHAR(50)`,
   `last_modified_by VARCHAR(50)`, standard data types/bounds per Checklist
   #28–38 such as `SMALLINT` for years, `DECIMAL(19,4)` for money, and
   right-sized `CHAR`/`VARCHAR` lengths, sensitive data encryption flags, and
   year/month partitioning for time-growing log/history tables). Summarize all
   checklist adjustments in the final chat summary for Dev/SA review. Outside
   checklist standards (when `standards_profile` is not `"checklist"`), keep
   unbounded Sheet types bare and require `input_adjustment_approval` for type,
   bound, or nullable changes. **Do not infer or propose triggers**; the Trigger
   field is always `N/A`. Never infer FKs solely from names or claim structural
   QA proves 3NF. No default DBMS is selected: retain null/unknown and ask when
   a physical decision depends on it.
3. Write [Design IR](assets/ir.schema.json) (set
   `design_context.standards_profile: "checklist"` and
   `design_context.logical_fk_only: true` when following the standard checklist).
   Entity confirmation uses **status**; diff changes use their separate
   `confirmation_status`. No partition means `partition: null` plus
   `partition_rationale`, not strategy `not needed`.
4. For updates, reconstruct/validate baseline, design complete proposed IR, then
   run `diff_ir.py`. Show concrete schema/document changes and obtain user
   confirmation before applying any update. Preserve untouched design/manual
   content. Bind confirmation to the previous DOCX and proposed IR hashes.
5. Run `qa_check.py --ir <ir.json> --stage design --checklist --json`; resolve
   blocking errors and record semantic uncertainties in findings without
   inventing approvals.

## Diagram, document and review

1. Read [rules-erd-partition.md](references/rules-erd-partition.md). Produce one
   complete column-level ERD **using only the installed `diagram-design` skill**
   (type `db-schema`) with this workflow's explicit density/style exceptions; do
   not build or substitute a custom local ERD renderer. Use template colors and
   unchanged Word geometry; dense content requires zoom, never omitted fields or
   extra diagrams. Never edit another skill globally. Also export a companion
   editable `.drawio` file via `scripts/export_drawio.py` so the ERD can be
   edited independently later (and uploaded to a share link if available).
2. Use `ir_utils.py fingerprints` / `plan-erd` for current fingerprints/reuse.
   Record `renderer: "diagram-design"`, `renderer_version`, palette, layout,
   `spec_path`, `image_path`, `drawio_path`, and optional `external_link`. Run
   `qa_check.py --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir> --json`.
   Inspect rendered semantic fidelity; valid PNG/geometry alone is insufficient.
3. Read [doc-structure.md](references/doc-structure.md), map inspected refs, and
   populate a separate DOCX copy using `build_docx.py build`. For updates use the
   previous DOCX as the inspected population base after checking standard-template
   structure. If the template has a `Link ERD` slot, populate it with an actual
   uploaded/shared ERD URL when available, otherwise `N/A`. Missing optional Part 2
   locations remain in internal QA.
4. Render and inspect every page, correct authorized layout defects and run
   `build_docx.py verify`. Record review evidence bound to the exact DOCX hash.
   Without a renderer deliver draft and explain the unchecked layout in chat.
5. Deliver the completed `.docx` and its companion editable `.drawio` ERD file,
   plus a concise chat explanation of assumptions, Sheet revision reconciliation,
   omitted optional content and status. ready_for_review requires automatic,
   semantic, ERD and rendered-page checks; it is never final Dev/SA sign-off.
