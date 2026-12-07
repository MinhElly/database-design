# Document Structure — Runtime Internal DOCX Template Mapping & Population

This reference guides **Step 5 (Document)** and **Step 6 (Review)** when inspecting a user-supplied internal DOCX template, building a runtime mapping from Design IR, populating a template copy via `scripts/build_docx.py`, and running deterministic Document QA.

> **Mandatory Internal-Template-Only Policy:**
> - An internal DOCX template supplied at runtime is **mandatory**.
> - **Never** generate a generic replacement DOCX template when the internal template is missing or incompatible.
> - **Never** modify or overwrite the original template (or a previous TKCSDL DOCX); always populate a new copy.
> - **Never** require users to redesign their internal template, add placeholders, or insert bookmarks, and **never** hardcode template-specific section names, filenames, or corporate wording in Python.

---

## 1. Responsibility Split

- **AI Agent:** Inspects `template_structure.json`, understands section semantics, identifies repeating blocks, maps Design IR fields to actual template elements, records incompatible/unresolved mappings, and reviews the output.
- **Python (`scripts/build_docx.py`):** Deterministically inspects the template, copies it safely, validates Design IR and template SHA-256, clones repeating blocks/rows, applies explicit mapping operations, preserves supported formatting, and runs deterministic Document QA (`verify_docx`).

---

## 2. Step-by-Step Runtime Workflow

### 2.1. Inspect the Supplied Template

```bash
python -m scripts.build_docx inspect --template <template.docx> --output template_structure.json
```

The inspection JSON (`template_inspection_version: "1.0.0"`) provides:
- `source`: `{ file, content_sha256, file_size_bytes }`
- `sections[]`: page dimensions (`mm`), orientation, margins (`mm`), `different_first_page`, header/footer counts.
- `styles_used[]`, `fields[]`, `content_controls[]` (e.g., TOC SDTs), `bookmarks[]` (if present, with resolved `start_body_index..end_body_index` and `element_refs`), and `unsupported_features[]` (reporting tracked changes, Word comments, or embedded OLE objects when present).
- `elements[]`: every top-level body paragraph (`ref: "p:<idx>"`, `body_index`, `style`, `text`, `has_page_break`, `has_drawing`, `has_tabs`, `detected_tokens`) and table (`ref: "tbl:<idx>"`, `style`, `row_count`, `col_count`, `column_widths_mm`, `merged_cells`, `repeating_header_rows`, `rows`).

### 2.2. Produce the Runtime Document Mapping

Create a lightweight runtime `document_mapping.json` (`mapping_version: "1.0.0"`) tailored to the inspected template. Mapping files are runtime artifacts—do not commit project-specific mappings to the repository.

Minimal contract (sanitized example):

```json
{
  "mapping_version": "1.0.0",
  "template_content_sha256": "<exact sha256 from template_structure.json>",
  "erd_policy": {
    "required": true,
    "status": "ready",
    "semantic_review_completed": true
  },
  "operations": [
    {
      "id": "cover-system-name",
      "op": "replace_paragraph_token",
      "target": "p:2",
      "token": "{{system_name}}",
      "source": "metadata.system_name",
      "required": true
    },
    {
      "id": "table-catalog",
      "op": "populate_table_rows",
      "target": "tbl:0",
      "source": "tables",
      "template_row_index": 1,
      "required": true,
      "columns": [
        { "col_index": 0, "source": "$index1" },
        { "col_index": 1, "source": "name" },
        { "col_index": 2, "source": "description", "default_if_missing": "" }
      ]
    },
    {
      "id": "erd-location",
      "op": "mark_erd_pending",
      "target": "p:8",
      "text": "[ERD pending — diagram generation unavailable]",
      "required": true
    },
    {
      "id": "table-details",
      "op": "repeat_block",
      "source": "tables",
      "block": { "start_body_index": 12, "end_body_index": 18 },
      "required": true,
      "item_operations": [
        { "op": "set_paragraph_text", "relative_ref": "p:0", "source": "$table_key" },
        {
          "op": "populate_table_rows",
          "relative_ref": "tbl:0",
          "source": "columns",
          "template_row_index": 1,
          "columns": [
            { "col_index": 0, "source": "$index1" },
            { "col_index": 1, "source": "name" },
            { "col_index": 2, "source": "data_type" },
            { "col_index": 3, "source": "$derived.nullable_flag" },
            { "col_index": 4, "source": "$derived.key_flag" },
            { "col_index": 5, "source": "$derived.column_description_with_notes" }
          ]
        },
        { "op": "set_paragraph_text", "relative_ref": "p:2", "source": "$derived.primary_key_summary" },
        { "op": "set_paragraph_text", "relative_ref": "p:3", "source": "$derived.foreign_keys_summary" }
      ]
    }
  ],
  "unresolved_mappings": [
    {
      "ir_path": "tables[*].partition",
      "required": false,
      "reason": "Supplied template contains no dedicated partition block."
    }
  ]
}
```

#### Supported Mapping Operations

- `set_paragraph_text`: Replaces text on a targeted paragraph (`p:<idx>` or `relative_ref`) while keeping `<w:pPr>`, `<w:rPr>`, `<w:br/>`, `<w:tab/>`, and drawings. Works on templates with **no** placeholder tokens.
- `replace_paragraph_token`: Targeted token replacement (single or multi-token `replacements[]`) on one addressed paragraph—never unrestricted document-wide search-and-replace.
- `set_table_cell`: Targets `tbl:<idx>:r<row>:c<col>` with optional `replace_token`.
- `populate_table_rows`: Deep-clones `template_row_index` once per item in an IR list, preserving cell widths, borders, shading, and merged cells. Supports `empty_behavior` (`"keep_empty_row"` / `"remove_template_row"`), `empty_row_values`, and `preserve_existing_rows: true` (appends new rows after `template_row_index` without deleting prior rows—used in Update Mode for revision history tables).
- `repeat_block`: Deep-clones a contiguous body block (`block.start_body_index..end_body_index` or `block.bookmark`) once per IR item, strips duplicate bookmark IDs in clones, applies `item_operations` using relative `p:<rel>` / `tbl:<rel>` refs, and removes the original prototype elements.
- `mark_erd_pending` / `insert_erd_image`: Preserves ERD insertion locations and captions. When `insert_erd_image` receives a verified PNG inside the workspace, it computes available page width/height from section margins, preserves aspect ratio without overflowing the page width, embeds the PNG directly (never external image links), and records per-block embedding metadata. If an image is missing or invalid, it never fabricates an image and keeps the document in **Draft** status.

#### Supported IR Source Expressions

- Direct dot-paths into Design IR (`metadata.system_name`, `metadata.signoff.prepared_date`, `name`, `data_type`, `default`, `reason`, etc.).
- Read-only deterministic projections: `$index1`, `$table_key`, `$derived.nullable_flag`, `$derived.unique_flag`, `$derived.key_flag`, `$derived.column_description_with_notes`, `$derived.primary_key_summary`, `$derived.foreign_keys_summary`, `$derived.unique_constraints_summary`, `$derived.check_constraints_summary`, `$derived.all_constraints_summary`, `$derived.index_columns_summary`, `$derived.index_detail`, `$derived.partition_summary`, `$derived.functional_dependencies_summary`, `$derived.denormalization_summary`, `$derived.triggers_summary`, `$derived.findings_summary`.

### 2.3. Populate a Copy of the Template

```bash
python -m scripts.build_docx build \
  --template <template.docx> \
  --ir <design_ir.json> \
  --mapping <document_mapping.json> \
  --output <TKCSDL.docx> \
  --report <build_report.json>
```

The builder automatically:
1. Validates Design IR with design-stage structural QA before modifying anything.
2. Verifies `template_content_sha256` against the actual template file (rejecting stale mappings).
3. Rejects any `--output` path that resolves to the source template.
4. Copies the template, resolves all element references before mutating XML, populates mapped content, flags Word fields for refresh on open when fields exist, saves the copy, and runs Document QA.

---

## 3. Required Content Coverage & Incompatible Templates

Map all applicable Design IR content supported by the template: system/module metadata, table catalog, table descriptions, columns (names, data types with length/precision/scale, nullability, defaults, descriptions), single and composite PKs/FKs, unique and check constraints, indexes and rationale, partitions and rationale, functional dependencies, approved denormalization exceptions, and unresolved findings/assumptions.

- **Never invent missing values:** Leave optional absent IR fields blank or explicitly marked pending.
- **Independent coverage enforcement:** `verify_docx` checks tables, columns, PKs, FKs, unique constraints, check constraints, indexes, and partitions directly from Design IR—**independently of `mapping.operations`**—so an omitted mapping cannot silently escape QA.
- **Incompatible or missing template locations:** Do **not** downgrade required design content (such as `CHECK` constraints or physical partitions) to optional merely because the template lacks a dedicated table. Map it into a compatible existing template section (e.g., an existing `Constraint` or `Physical Design` section) when accurate without altering template conventions; if no compatible section exists, record `unresolved_mappings` with `required: true` so Document QA reports the blocker and keeps the document in **`draft`** status.

---

## 4. Formatting Preservation & Known Limitations

- **Verified preserved (supported):** Paragraph styles (`<w:pPr>`), run formatting (`<w:rPr>`), inline page breaks (`<w:br/>`), tabs (`<w:tab/>`), embedded drawings/logos, cloned table row styles/borders/shading, column widths (`<w:tblGrid>`), horizontally/vertically merged cells on untouched/cloned rows, section dimensions/orientation/margins, headers/footers (including `different_first_page`), and untouched TOC content controls (`<w:sdt>`).
- **Explicit limitations (not performed by `python-docx`):**
  - `python-docx` does **not** recalculate Word pagination, page breaks, Table of Contents entries, List of Figures/Tables, or `PAGE`/`NUMPAGES` fields. (`<w:updateFields w:val="true"/>` is added so Word prompts to update fields upon opening.)
  - Complex nested tables inside repeating blocks, SmartArt, embedded OLE objects, and custom XML data bindings are not directly editable by the builder and must be reported as unsupported if targeted.

---

## 5. Draft Status & Document Verification

Run standalone verification anytime:

```bash
python -m scripts.build_docx verify \
  --template <template.docx> \
  --ir <design_ir.json> \
  --mapping <document_mapping.json> \
  --docx <TKCSDL.docx> \
  --json
```

- Document QA is strictly separate from IR structural QA (`scripts/qa_check.py`).
- **Per-block ERD & artwork verification:** `verify_docx` verifies that every original template image (e.g., cover artwork) remains intact AND that every expected ERD PNG's SHA-256 is actually embedded in `<w:drawing>` relationships with the expected drawing count increase—checking only that the DOCX contains an image is never sufficient.
- **Delivery gate (`draft` vs `ready_for_review`):** A generated DOCX transitions to **`ready_for_review`** ONLY when: (1) IR structural QA (`delivery` stage) and Document QA pass with zero errors, (2) all required IR content is verified present in the DOCX, (3) all required ERDs are embedded and `erd_policy.semantic_review_completed: true` is recorded after visual/semantic inspection, (4) `target_dbms` is confirmed, (5) no blocking IR findings remain, and (6) zero unresolved mappings remain. **`ready_for_review` does not mean approved or final delivery.**
- **Honest reporting:** Always distinguish `checked_artifacts` (DOCX readability, source template SHA-256 unchanged, independent IR-to-DOCX coverage, embedded ERD SHA-256 & drawing counts, repeating block counts, section geometry & headers/footers) from `not_checked` (visual layout rendering unless rendered and inspected via Word/LibreOffice, and Word pagination/TOC recalculation).
- **Update Mode safeguards:** When updating a previous TKCSDL DOCX, pass `--previous-docx <previous.docx>` and optional `mapping.update_context` (`previous_docx_sha256`, `preserved_manual_snippets`, `expected_revision_versions`, `baseline_complete`, `unresolved_destructive_changes`). `build_docx` refuses to overwrite either the original template or the previous DOCX, verifies manual snippet and revision history preservation, and forces **`draft`** whenever unresolved destructive changes, incomplete baseline reconstruction, or unsupported Word features exist (see [update-mode.md](./update-mode.md)).
