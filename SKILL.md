---
name: database-design
description: >-
  Architect relational schemas and generate or update Database Design
  Specifications (TKCSDL) in DOCX format from an "Input CSDL" spreadsheet,
  UI mockups, and optional previous TKCSDL DOCX versions. Use when designing
  3NF schemas, auditing indexes/partitions, partitioning ERDs with
  diagram-design, or producing template-based database documentation.
compatibility: >-
  Requires Python 3.10+ (openpyxl, python-docx, jsonschema, Pillow) and the
  diagram-design skill (Node.js/Playwright) for HTML/SVG/PNG ERD rendering.
metadata:
  version: "0.1.0"
  domain: database-architecture
  spec: agentskills.io/specification
---

# Database Design (TKCSDL)

> **Context-driven architecture & documentation.** Confirm the target DBMS, operating mode, and business semantics before generating final specs. Every input source flows into a single Intermediate Representation (IR) defined in [assets/ir.schema.json](assets/ir.schema.json).

---

## Selective Reading Rule

**Do NOT load all reference files at once.** Read only the reference file required for your current step:

| Task / Phase | File to Read | When to Load |
| :--- | :--- | :--- |
| Parsing sheet & mockup | [references/input-schema.md](references/input-schema.md) | Extracting `Input CSDL` columns or mapping UI mockup fields |
| Normalization audit | [references/rules-3nf.md](references/rules-3nf.md) | Checking 1NF/2NF/3NF (`R3NF-*`) and logging denormalization exceptions |
| Performance & naming | [references/rules-performance.md](references/rules-performance.md) | Auditing data types, indexes, partitioning, retention, `snake_case` |
| ERD partitioning & render | [references/rules-erd-partition.md](references/rules-erd-partition.md) | Splitting ERDs (8–15 tables), stub tables, `diagram-design` integration |
| DOCX generation | [references/doc-structure.md](references/doc-structure.md) | Populating `assets/TKCSDL_template.docx` placeholders & bookmarks |
| Update mode (Mode B) | [references/update-mode.md](references/update-mode.md) | Diffing/merging against a prior `TKCSDL.docx` version |

---

## Decision Checklist (Before Executing)

Verify these inputs before running the pipeline:

1. **Operating Mode**: Is this **Mode A (New Design)** or **Mode B (Update from previous `.docx`)**?
2. **Target DBMS**: Confirm `postgresql`, `mysql`, `sqlserver`, or `oracle` before finalizing types, indexes, and partitions.
3. **Template & Brand Profile**: Confirm `assets/TKCSDL_template.docx` and `assets/brand-profile.json` exist (copy from [assets/brand-profile.example.json](assets/brand-profile.example.json) if onboarding a new brand).
4. **Module Boundaries**: Does `Input CSDL` provide a `Module`/`Phân hệ` column? If not, auto-cluster by FK graph/prefix and ask the user to confirm before locking ERDs.

---

## Pipeline & Script Routing

### Mode A — New Design

1. **Parse Inputs → IR**:
   - `python -m scripts.parse_input --input <sheet> --dbms <dbms> --output ir.json` ([scripts/parse_input.py](scripts/parse_input.py))
   - *(Optional)* `python -m scripts.parse_mockup --ir ir.json --mockup <path> --output ir.json` ([scripts/parse_mockup.py](scripts/parse_mockup.py))
2. **Validate 3NF & Performance**:
   - `python -m scripts.validate_3nf --ir ir.json --output ir.json` ([scripts/validate_3nf.py](scripts/validate_3nf.py))
   - `python -m scripts.validate_perf --ir ir.json --output ir.json` ([scripts/validate_perf.py](scripts/validate_perf.py))
3. **Partition & Render ERDs**:
   - `python -m scripts.partition_erd --ir ir.json --specs-dir erd_specs --output ir.json` ([scripts/partition_erd.py](scripts/partition_erd.py))
   - `python -m scripts.render_diagrams --ir ir.json --out-dir erd_renders --brand-profile assets/brand-profile.json --output ir.json` ([scripts/render_diagrams.py](scripts/render_diagrams.py))
4. **Build DOCX & QA**:
   - `python -m scripts.build_docx --ir ir.json --template assets/TKCSDL_template.docx --output TKCSDL.docx` ([scripts/build_docx.py](scripts/build_docx.py))
   - `python -m scripts.qa_check --ir ir.json` ([scripts/qa_check.py](scripts/qa_check.py))

### Mode B — Update from Previous DOCX

1. **Extract Previous & New IRs**:
   - `python -m scripts.parse_prev_doc --docx <prev_docx> --output prev_ir.json` ([scripts/parse_prev_doc.py](scripts/parse_prev_doc.py))
   - Parse updated `Input CSDL` (+ mockups) into `new_ir.json`.
2. **Diff, Merge & Flag Breaking Changes**:
   - `python -m scripts.diff_ir --prev prev_ir.json --new new_ir.json --output ir.json` ([scripts/diff_ir.py](scripts/diff_ir.py))
3. **Validate, Selectively Re-render & Build**:
   - Run `validate_3nf`, `validate_perf`, and `partition_erd` on `ir.json`.
   - Run `render_diagrams` **without** `--force` so unchanged module ERDs reuse cached renders by `content_hash`.
   - Run `build_docx` (bumps version, appends revision history, highlights changes) and `qa_check`.

---

## Anti-Patterns to Avoid

| Anti-Pattern | Why It Fails | Required Practice |
| :--- | :--- | :--- |
| Cramming all tables into one ERD | Exceeds `diagram-design` layout budget; unreadable text | Partition into Level 1 overview + Level 2 modules (8–15 tables + stubs) |
| Auto-rewriting 3NF findings silently | Heuristic detection lacks business context | Emit suggestions (`auto_suggested: true`), honor approved exceptions |
| Treating mockup fields as verified DB truth | UI labels often differ from persistence design | Flag inferred columns/mappings with `needs_confirmation: true` |
| Missing FK indexes or PK/FK type mismatches | Causes slow joins, lock escalation, migration failures | Enforce `RPERF-02` & `RPERF-04` for every foreign key |
| Skipping silent parse errors in Mode B | Drops handwritten business notes without warning | Halt/warn immediately when a prior DOCX table breaks template structure |
| Uncached full ERD re-renders | Causes nondeterministic layout drift across versions | Cache renders by `content_hash`; re-render only affected modules |

---

## Quality Gates (Mandatory Before Delivery)

Run [scripts/qa_check.py](scripts/qa_check.py) and verify:
- Every table defines a primary key and appears in at least one Level 2 ERD.
- Every foreign key references an existing table/column with matching data type.
- All `diagram-design` outputs pass `self_check.py` with zero clipped or overlapping labels.
- Document table/column counts match `ir.json`; Mode B changelog reconstructs the structural diff cleanly.
