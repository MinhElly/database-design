---
name: database-design
description: >-
  Design relational databases from the standard Input CSDL Excel workbook and
  create or update a TKCSDL DOCX using the supplied standard internal Word
  template. Use for this internal Dev/SA workflow, including schema review,
  justified indexes/partitions and one complete ERD.
compatibility: >-
  Python 3.10+ (runtime deps auto-bootstrapped via scripts/ensure_runtime.py on
  first run). Prefer diagram-design for ERDs; an available local renderer may be
  used as fallback. Word or LibreOffice is needed for page rendering before
  ready_for_review. Intended for Codex, Claude Code, Gemini CLI, Antigravity and
  any Agent Skills host on Windows, Linux and macOS.
metadata:
  version: "1.0.0-rc.1"
  ir_schema_version: "1.1.0"
  domain: database-architecture
---

# Database Design (TKCSDL)

Internal pilot for developers and solution architects, who review the final design.
Deliver **one completed `.docx`**. Manage JSON, mappings, ERD source/PNG, diffs and
QA internally in a work directory outside Git. Never ask the user to author JSON
or run scripts. Read [output-contract.md](references/output-contract.md) for the
single authoritative presentation, input ownership, scope and delivery contract.

## Preflight and inputs

- Require standard Input CSDL `.xlsx`/`.xlsm` and the standard internal DOCX template
  at runtime. Optional mockups supplement the workbook. Do not replace missing
  inputs with generic templates/specs. Real corporate files are not distributed;
  synthetic fixtures do not prove compatibility with the actual standard template.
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

1. Extract using `parse_input.py --input <input.xlsx> --output <raw.json>` and read
   [input-schema.md](references/input-schema.md). Preserve input type/bounds,
   nullable and UI filter flags, with source cells. Missing bounds on an
   unbounded BA type (`VARCHAR`, `DECIMAL`) may be filled with `status: "proposed"`
   and rationale (`QA-INPUT-BOUND-PROPOSED` warning, disclosed in chat). Altering
   an explicitly supplied BA type, bound or nullable requires user confirmation;
   if a PK conflicts with explicit nullable, ask to adjust nullable. Filter is an
   access clue, not an automatic index.
2. Read [rules-3nf.md](references/rules-3nf.md) and
   [rules-performance.md](references/rules-performance.md). Analyze business
   dependencies, PK/FK, uniqueness, justified indexes and partitioning. Never infer
   FKs solely from names or claim structural QA proves 3NF. No default DBMS is
   selected: retain null/unknown and ask when a physical decision depends on it.
3. Write [Design IR](assets/ir.schema.json). Entity confirmation uses **status**;
   diff changes use their separate `confirmation_status`. No partition means
   `partition: null` plus `partition_rationale`, not strategy `not needed`.
4. For updates, reconstruct/validate baseline, design complete proposed IR, then
   run `diff_ir.py`. Show concrete schema/document changes and obtain user
   confirmation before applying any update. Preserve untouched design/manual
   content. Bind confirmation to the previous DOCX and proposed IR hashes.
5. Run `qa_check.py --ir <ir.json> --stage design --json`; resolve blocking errors
   and record semantic uncertainties in findings without inventing approvals.

## Diagram, document and review

1. Read [rules-erd-partition.md](references/rules-erd-partition.md). Produce one
   complete column-level ERD; prefer diagram-design with this workflow's explicit
   density/style exceptions. An available local fallback is authorized. Use
   template colors and unchanged Word geometry; dense content requires zoom,
   never omitted fields or extra diagrams. Never edit another skill globally.
2. Use `ir_utils.py fingerprints` / `plan-erd` for current fingerprints/reuse.
   Record renderer/version, palette, layout and artifact paths. Run
   `qa_check.py --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir> --json`.
   Inspect rendered semantic fidelity; valid PNG/geometry alone is insufficient.
3. Read [doc-structure.md](references/doc-structure.md), map inspected refs, and
   populate a separate DOCX copy using `build_docx.py build`. For updates use the
   previous DOCX as the inspected population base after checking standard-template
   structure. Missing optional Part 2 locations remain in internal QA.
4. Render and inspect every page, correct authorized layout defects and run
   `build_docx.py verify`. Record review evidence bound to the exact DOCX hash.
   Without a renderer deliver draft and explain the unchecked layout in chat.
5. Deliver only the DOCX and concise chat explanation of assumptions, omitted
   optional content and status. ready_for_review requires automatic, semantic,
   ERD and rendered-page checks; it is never final Dev/SA sign-off.
