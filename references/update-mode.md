# Update Mode (Mode B) — Diff, Merge & Preservation Rules

When the user supplies a previous `TKCSDL.docx` alongside updated `Input CSDL` / mockups, run Mode B instead of regenerating from scratch.

## 1. Strict Template Parsing (`parse_prev_doc.py`)

- Extract `prev_ir.json` from the standard tables and headings defined in [doc-structure.md](./doc-structure.md).
- **Never fail silently**: If manual edits in the previous `.docx` break expected table headers or column counts, emit an explicit warning with the section/table location and halt or request user confirmation before merging.

## 2. Diff Classification (`diff_ir.py`)

Compare `prev_ir.json` and `new_ir.json` using stable key `schema.table` and `schema.table.column`:

- **Tables**: `added`, `removed`, `renamed` (heuristic match when high column overlap + manual confirmation), `modified`.
- **Columns**: `added`, `removed`, `renamed`, `type_changed`, `nullability_changed`, `key_changed`, `default_changed`.
- **Indexes / Partitions / Triggers**: `added`, `removed`, `modified`.

### Breaking-Change Warnings

Emit `category: "breaking_change"` (`severity: "warning"` or `"error"`) whenever:
- A table or column is **dropped**.
- A column's **data type** changes incompatibly (e.g., narrowing length, string -> numeric).
- A **Primary Key** definition changes.
- A `nullable: true` column becomes `nullable: false` without a default value.

## 3. Preserving Handwritten Content

- Preserve `manual_notes` and handwritten business `description` edits from `prev_ir.json` keyed by `schema.table.column` (and `schema.table` for table-level descriptions) when the new sheet leaves them blank or unchanged.
- If both `prev_ir` and `new_ir` modified the same description differently, keep `new_ir` or flag a merge conflict for review.

## 4. Selective ERD Re-rendering & Versioning

- Compute `affected_modules`: modules containing any added/removed/modified table, column, or FK.
- Re-render ERDs **only** for `affected_modules` (plus Overview ERD if inter-module FKs changed). Reuse cached PNG/SVG files for all unaffected modules.
- Increment document version (e.g., `1.0` -> `1.1` for minor, `2.0` for breaking/major), append a new row to `revision_history`, and populate the **"Thay đổi so với phiên bản trước"** section with highlighted changes.

## 5. Mode B Round-Trip QA

Verify that applying the generated changelog to `prev_ir.json` (plus non-structural note merges) reconstructs the structural state of `new_ir.json`.
