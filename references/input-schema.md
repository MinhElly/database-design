# Input Schema — Raw Input Extraction & AI Semantic Interpretation

This reference guides **Step 1 (Understand)** when extracting Excel workbooks via `scripts/parse_input.py`, interpreting the resulting **Raw Input JSON**, cross-checking optional UI mockups, and mapping confirmed vs inferred facts into the **Design IR** ([assets/ir.schema.json](../assets/ir.schema.json)).

> **Real Workbook Compatibility Notes (Sanitized):** `scripts/parse_input.py` has been verified against a real internal multi-sheet `Input CSDL` workbook without hardcoding its sheet names or layout. Key structural patterns observed (never assumed universal):
> - **Multi-section overview sheets:** A single overview tab may stack multiple sections vertically (header banner, conventions, revision log, table catalog with internal hyperlinks and dynamic `COUNTA`/`INDIRECT` formulas, and a relationship matrix with cardinality dropdowns) starting at an offset column rather than `A1`.
> - **One-sheet-per-table & dropdown conventions:** Generic types without bounds (e.g., `VARCHAR`, `DECIMAL`) are normal BA input. Always preserve the raw BA input verbatim in `input_data_type` (with source cell) for traceability. When designing under the standard internal Checklist (`standards_profile: "checklist"`), align types/bounds/naming/PK/audit directly to [checklist-standards.md](checklist-standards.md) without pausing to ask for confirmation, and summarize adjustments in chat. Outside checklist mode, keep unbounded types bare (`length: null` / `precision: null` / `scale: null`) unless explicitly confirmed via `input_adjustment_approval`. Capture an explicit Required/NOT NULL flag as `input_required: true`; a blank BA flag is not evidence for a Y in the Word Nullable column.
> - **Pre-filled blank template tabs:** A template worksheet for new tables may contain pre-filled row-numbering formulas (`=IF(...,"",ROW()-...)`), so `is_empty` is `false` even though zero business fields are populated. Identify and skip unfilled template tabs by inspecting their content, never by `is_empty` alone.
> - **Inline prose keys:** Primary/foreign/unique semantics may appear inside business description text or a separate relationship matrix rather than a dedicated `Key` column.

---

## 1. Two-Layer Separation: Raw Input JSON vs Design IR

Keep source evidence strictly separated from database design:

| Artifact | Produced By | Purpose | Contains |
| :--- | :--- | :--- | :--- |
| **Raw Input JSON** (`raw_input_version: "1.0.0"`) | `scripts/parse_input.py` (Python, deterministic) | Lossless, traceable snapshot of workbook evidence | Source file hash, all sheets (including hidden/empty), cell coordinates, original values/types, formulas + cached-value status, merged ranges, comments, hyperlinks, data validations, semantic formatting |
| **Design IR** ([assets/ir.schema.json](../assets/ir.schema.json), `ir_version: "1.1.0"`) | AI Agent (semantic reasoning) | Validated relational database design | Modules, tables, columns, composite/check constraints, FDs, indexes, partitions, mockup trace, update diffs, findings, and `sources` pointers back to Raw Input locations |

No separate JSON Schema file is maintained for Raw Input JSON because `scripts/parse_input.py` emits the contract deterministically and avoids unnecessary schema duplication.

---

## 2. Raw Input JSON Contract (`scripts/parse_input.py`) & Google Sheets Input (`scripts/fetch_sheet.py`)

When the input is a **Google Sheets link** (`https://docs.google.com/spreadsheets/d/<file_id>/...`), fetch a deterministic `.xlsx` snapshot and extract any revision history rows from the **Tổng quan / Overview** (or dedicated Revision Log) tab first:

```bash
<python-interpreter> "<skill-root>/scripts/fetch_sheet.py" fetch --url "<google_sheet_url>" --output-dir <work_dir/sheet> --json
```

If the link requires authenticated browser/plugin export (e.g., via `gdrive`/`gsheets` plugin), save the exported `.xlsx` into `<work_dir/sheet>` and pass `--snapshot <exported.xlsx>` to `fetch_sheet.py` so provenance (`file_id`, `url`, `content_sha256`, `access_level: "viewer"`) and any in-sheet **Tổng quan / Revision Log** rows are recorded deterministically. **The source Google Sheet is strictly read-only: never edit or write back to the Sheet even when Editor access exists; report any discrepancies to the user.**

> **Viewer-Only Permission Note:** Under **Viewer** access, Google Drive's Version History API (`revisions.list`) is blocked by Google. Never fabricate Drive revision IDs or timestamps. Instead, disclose the Viewer limitation, unify revision entries with the **Tổng quan / Overview** (or Revision Log) tab (writing one corresponding row per entry), and reconcile changes using: (1) the **Tổng quan / Revision Log** tab, (2) saved local snapshot hashes, (3) the previous DOCX's revision history table, and (4) `scripts/diff_ir.py`.

Then run deterministic Excel extraction:

```bash
<python-interpreter> "<skill-root>/scripts/parse_input.py" --input <workbook.xlsx> --output <raw_input.json>
```

Optional `--sheet <name>` (repeatable) restricts output to specific tabs; omitting `--sheet` extracts **all** worksheets in original tab order without discarding unknown, hidden, or empty sheets.

### Structure Overview

- `raw_input_version`: Contract version string (`"1.0.0"`).
- `source`: `{ file, format, content_sha256, file_size_bytes }` (basename only, no machine-specific paths or timestamps, ensuring deterministic output).
- `summary`: `{ sheet_count, visible_sheet_count, hidden_sheet_count, formula_cell_count, formula_cells_missing_cache }`.
- `warnings`: List of extraction warnings (e.g., macro-enabled `.xlsm` loaded without executing macros, or formula cells lacking cached values).
- `sheets[]`: Ordered list matching Excel tab order:
  - `index` (0-based tab index), `name`, `visibility` (`"visible"`, `"hidden"`, `"veryHidden"`), `is_empty`, `used_range` (compact bounding range or `null`), `non_empty_row_count`, `non_empty_cell_count`.
  - `merged_cells[]`: Sorted list of `{ range, anchor, min_row, max_row, min_col, max_col }`. Merged values are **never** silently copied into non-anchor cells.
  - `data_validations[]`: Sorted list of `{ type, sqref, formula1?, formula2?, allow_blank? }` (often captures dropdown enum/key options).
  - `rows[]`: Only rows containing at least one populated cell (`{ row, cells[] }`), avoiding huge trailing blank ranges.
    - Each cell: `{ coord, row, col, col_letter, value, value_type }` plus optional:
      - Formula fields (when `value_type == "formula"`): `formula`, `cached_value`, `cached_value_type`, `cached_value_available` (`true`/`false`), `is_array_formula` (when array formula). Formulas are **never** evaluated; missing cached results remain `null` with `cached_value_available: false`.
      - `merged_range` (when the cell is the anchor of a merged range).
      - `comment`: `{ text, author? }`.
      - `hyperlink`: `{ target?, location?, tooltip? }`.
      - `formatting`: Only non-default semantic cues (`bold`, `italic`, `strike`, `font_color`, `fill_color`, `number_format`).

### Sanitized Raw Input JSON Excerpt

```json
{
  "raw_input_version": "1.0.0",
  "source": {
    "file": "sanitized_oms_input.xlsx",
    "format": "xlsx",
    "content_sha256": "<64-char sha256>",
    "file_size_bytes": 6842
  },
  "summary": {
    "sheet_count": 3,
    "visible_sheet_count": 2,
    "hidden_sheet_count": 1,
    "formula_cell_count": 1,
    "formula_cells_missing_cache": 1
  },
  "warnings": [
    "1 formula cell(s) have no cached value in the workbook; formulas are not evaluated."
  ],
  "sheets": [
    {
      "index": 0,
      "name": "Danh mục bảng",
      "visibility": "visible",
      "is_empty": false,
      "used_range": "A1:E4",
      "non_empty_row_count": 4,
      "non_empty_cell_count": 14,
      "merged_cells": [
        { "range": "A1:E1", "anchor": "A1", "min_row": 1, "max_row": 1, "min_col": 1, "max_col": 5 }
      ],
      "data_validations": [],
      "rows": [
        {
          "row": 1,
          "cells": [
            {
              "coord": "A1",
              "row": 1,
              "col": 1,
              "col_letter": "A",
              "value": "Hệ thống Quản lý Đơn hàng (OMS)",
              "value_type": "string",
              "merged_range": "A1:E1",
              "formatting": { "bold": true, "fill_color": "#D9E1F2" }
            }
          ]
        }
      ]
    }
  ]
}
```

---

## 3. AI Semantic Interpretation Guide

When interpreting `raw_input.json` to build the Design IR, follow these rules:

### 3.1. Classify Worksheet Roles by Content (Never Fixed Names or Order)

Inspect every sheet's `visibility`, `is_empty`, `used_range`, top rows, merged titles, and column patterns to classify its role:

- **System / document metadata:** Key-value pairs describing system name, customer, document code, version, target DBMS, or conventions.
- **Module / subsystem overview:** Business domain groupings and scope notes.
- **Table catalog:** Summary list of tables, business purposes, module assignments, and optional volume/retention hints.
- **Relationship / FK matrix:** Inter-table relationships, cardinalities, or referential integrity rules.
- **Detailed table/column definitions:** Either one sheet per table or a multi-table listing containing columns, types, nullability, keys, constraints, defaults, descriptions, and notes.
- **Code rules / lookup catalogs:** Auto-generated code formats or enum/reference value tables.
- **Sample, blank, or hidden sheets:**
  - If a sheet is empty (`is_empty: true`) or clearly an unfilled template/example sheet (e.g., placeholder text like `table_sample` / `Mẫu`), skip it from schema modeling **and explicitly note which sheet(s) were skipped and why**.
  - If a sheet has `visibility: "hidden"` or `"veryHidden"`, inspect its content to see whether it holds lookup lists (referenced by `data_validations`), archived definitions, or deprecated tables—never silently ignore it or blindly include it as active schema without noting its hidden status.

### 3.2. Reconstruct Headers, Multi-Row Headers & Header Aliases

- Detect header rows using content semantics + cues (`formatting.bold`, `formatting.fill_color`, `merged_cells`) rather than assuming Row 1.
- For **multi-row grouped headers**, read `merged_cells` spans to combine parent group labels with child sub-column labels (e.g., merged `"Ràng buộc"` over `C2:E2` + child headers `"PK"`, `"FK"`, `"Unique"` in `C3:E3` → `Ràng buộc / PK`, `Ràng buộc / FK`, `Ràng buộc / Unique`).
- Resolve Vietnamese and English header aliases semantically (examples, non-exhaustive):
  - Table: `Tên bảng`, `Bảng`, `Table`, `Table Name`, `Entity`
  - Column: `Tên cột`, `Trường`, `Column`, `Field`, `Attribute`
  - Data type: `Kiểu dữ liệu`, `Kiểu`, `Data Type`, `Type`, `Length`
  - Nullability: `Null`, `Nullable`, `Bắt buộc`, `Required`, `NOT NULL`
  - Keys & refs: `Khóa`, `Key`, `PK`, `FK`, `Unique`, `Tham chiếu`, `FK Ref`, `Referenced Table`
  - Meaning & rules: `Mô tả`, `Diễn giải`, `Description`, `Ghi chú`, `Notes`, `Default`, `Mặc định`, `Constraint`, `Ràng buộc`
  - Resolve boolean flags according to the header's meaning: Required=Y or Nullable=N explicitly means `input_required: true`. Preserve input nullable; ask for adjustment if incompatible with a designed PK. Propose missing bounds on unbounded BA types with `status: "proposed"` (warning + chat disclosure); obtain confirmation before altering explicitly supplied types/bounds.

### 3.3. Interpret Formatting, Comments, Formulas & Data Validations

- **`formatting.strike: true`:** Treat struck-through rows/cells as potentially deprecated or removed; flag for confirmation rather than silently dropping or shipping as active.
- **`comment` & `hyperlink`:** Read comments for constraints, enum codes, or pending questions; read internal hyperlinks (`location`) for links between a table catalog and per-table sheets.
- **`data_validations`:** Inspect list validations (`formula1`) for allowed enum values or flag vocabularies.
- **Formula cells (`value_type: "formula"`):**
  - When `cached_value_available: true`, use `cached_value` with awareness of the underlying `formula`.
  - When `cached_value_available: false`, **never fabricate a computed result**. Inspect whether the formula is purely presentational (e.g., row numbering `=ROW()-1` or summary counts) or business-critical; if business-critical, log a finding (`needs_confirmation: true`).

### 3.4. Distinguish Explicit vs Inferred Requirements (`status`)

Set the `status` field on tables, columns, constraints, indexes, partitions, triggers, modules, workloads, functional dependencies, and findings using the Design IR's `$defs/confirmation_status` enum (do **not** write a `confirmation_status` key on these objects—`confirmation_status` is used only on `ir.diff.changes`):

- **`confirmed`:** Explicitly stated in the Excel workbook (or confirmed stakeholder spec) with verifiable `sources` coordinates.
- **`inferred`:** Deduced from UI mockups, naming conventions, indirect notes, or cross-sheet hints (also set `needs_confirmation: true` where supported).
- **`proposed`:** Designer-selected technical choices absent from BA input (PK/FK, normalized child tables, defaults, indexes or partition decisions). These choices are part of the requested design; record rationale and `auto_suggested: true` without waiting for BA to supply technical specifications.
- **`pending_confirmation`:** Incomplete, ambiguous, or DBMS/workload-dependent decisions awaiting stakeholder sign-off.

**Do not fabricate business facts. Do perform technical design.** Preserve source values separately and select defensible technical parameters under the requested design scope. There is no default DBMS: retain null/unknown and ask when needed. Preserve input type/nullable/filter and require confirmation for corrections; keep rationale in design_rationale. Estimated workloads must be labelled assumptions, never reported as measurements. Ask only when a business ambiguity or compatibility requirement cannot be safely resolved from context.

Use `chưa cấp` for unknown organizational metadata, not as a substitute for a technical choice. Display exact input/confirmed SQL types using the shared formatter: unbounded Sheet types stay bare (e.g., `VARCHAR`, never `VARCHAR(chưa cấp)` or guessed `VARCHAR(255)`), and native/fixed types have no artificial storage-length marker. Nullable is N only for `input_required: true`, otherwise empty. An absent FK and false/unknown Unique are empty. Triggers are never inferred and always render as `N/A`. Keep traceability in `sources`/QA and report the input files in chat, not at the start of every table. The change-log operation date can use the actual execution date in the user's timezone; it is not a sign-off date.

### 3.5. Preserve Source Traceability in Design IR

Every table, column, and finding mapped from Raw Input JSON should carry `sources` entries tracing back to the exact workbook coordinate:

```json
{
  "file": "sanitized_oms_input.xlsx",
  "sheet": "Chi tiết cột",
  "location": "A4:H4",
  "source_type": "excel",
  "excerpt": "orders.customer_id BIGINT NOT NULL FK -> customers.id"
}
```

For multi-sheet definitions (e.g., table listed in a catalog sheet and detailed in a per-table sheet), attach **both** `sources` entries to the canonical Design IR table.

### 3.6. Cross-Reference Sheets and UI Mockups

- **Cross-sheet reconciliation:** Verify consistency across metadata, table catalog, relationship matrices, and detailed column sheets (e.g., every table in the catalog has detail columns; every FK target exists and matches key types).
- **UI mockups (secondary cross-check):** Analyze supplied mockups (screenshots, wireframes, HTML/JSON specs) using available AI capabilities and populate `ir.mockup_trace` (`mappings`, `unmapped_screen_fields`, `unmapped_db_columns`). Excel remains the primary structured business input; any field suggested only by mockups MUST carry `status: "inferred"`, `needs_confirmation: true`, `auto_suggested: true`, and `source_type: "mockup"`.

### 3.7. Conflict Detection, Incomplete Information & Blocking Assessment

When information is missing, duplicated, or conflicting across sheets or mockups:

1. Do **not** silently overwrite or discard conflicting entries.
2. Record a structured item in `ir.findings` referencing all conflicting `sources` locations.
3. Explicitly assess and state whether the uncertainty is:
   - **Blocking logical design** (e.g., contradictory entity ownership, missing column types/meanings that prevent modeling, unresolvable FK target).
   - **Technical design responsibility** (absent PK/FK/index/partition details → propose design with rationale; missing bounds on unbounded Sheet types → keep exact bare type from Sheet, **never** guess or propose lengths; altering any Sheet type/bounds/nullable → obtain explicit confirmation; triggers → do not infer, always `N/A`; unknown DBMS → ask when needed). A real deployment compatibility conflict can block finalization; ordinary BA omissions do not.
   - **Non-blocking / advisory** (e.g., minor description mismatch between catalog and detail sheet → adopt the more specific source as working value and flag for stakeholder confirmation).
