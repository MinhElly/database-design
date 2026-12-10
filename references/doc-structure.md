# Document Structure — Runtime Internal DOCX Template Mapping & Population

This reference guides **Step 5 (Document)** and **Step 6 (Review)** when inspecting a user-supplied internal DOCX template, building a runtime mapping from Design IR, populating a template copy via `scripts/build_docx.py`, and running deterministic Document QA.

> **Mandatory Internal-Template-Only Policy:**
> - An internal DOCX template supplied at runtime is **mandatory**.
> - **Never** generate a generic replacement DOCX template when the internal template is missing or incompatible.
> - Populate a new copy. Any change to the template asset or its page geometry requires explicit user approval of a concrete proposed change/preview before modification. Do not change the template merely to fit a large ERD.
> - **Never** require users to redesign their internal template, add placeholders, or insert bookmarks, and **never** hardcode template-specific section names, filenames, or corporate wording in Python.

---

## 1. Responsibility Split

- **AI Agent:** Inspects `template_structure.json`, understands section semantics, identifies repeating blocks, maps Design IR fields to actual template elements, records incompatible/unresolved mappings, and reviews the output.
- **Python (`scripts/build_docx.py`):** Deterministically inspects the template, copies it safely, validates Design IR and template SHA-256, clones repeating blocks/rows, applies explicit mapping operations, preserves supported formatting, and runs deterministic Document QA (`verify_docx`).

Presentation follows [output-contract.md](output-contract.md).

## 2. Step-by-Step Runtime Workflow

### 2.1. Inspect the Supplied Template

```bash
<python-interpreter> "<skill-root>/scripts/build_docx.py" inspect --template <template.docx> --output template_structure.json
```

The inspection JSON (`template_inspection_version: "1.0.0"`) provides:
- `source`: `{ file, content_sha256, file_size_bytes }`
- `sections[]`: page dimensions (`mm`), orientation, margins (`mm`), `different_first_page`, header/footer counts. `visual_style` inventories explicit template text colors/fills/fonts for a template-derived ERD profile; resolve theme colors/contrast through template inspection before drawing, never silently select diagram-design defaults.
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
        { "col_index": 2, "source": "description", "default_if_missing": "chưa cấp" }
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
            { "col_index": 2, "source": "$derived.data_type_with_length" },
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

- `set_paragraph_text`: Replaces text on a targeted paragraph (`p:<idx>` or `relative_ref`) while keeping paragraph/run formatting, page breaks and drawings. Whole-text replacement clears old soft breaks/tabs; token replacement preserves them. Works on templates with **no** placeholder tokens.
- `replace_paragraph_token`: Targeted token replacement (single or multi-token `replacements[]`) on one addressed paragraph—never unrestricted document-wide search-and-replace.
- `set_table_cell`: Targets `tbl:<idx>:r<row>:c<col>` with optional `replace_token`.
- `populate_table_rows`: Deep-clones `template_row_index` once per item in an IR list, preserving cell widths, borders, shading and unambiguous horizontal merges; vertical merges in repeated data rows require a different block mapping. Supports `empty_behavior` (`"keep_empty_row"` / `"remove_template_row"`), `empty_row_values`, and `preserve_existing_rows: true` (appends new rows after `template_row_index` without deleting prior rows—used in Update Mode for revision history tables).
- `repeat_block`: Deep-clones a contiguous body block (`block.start_body_index..end_body_index` or `block.bookmark`) once per IR item, strips duplicate bookmark IDs in clones, applies `item_operations` using relative `p:<rel>` / `tbl:<rel>` refs, and removes the original prototype elements.
- `mark_erd_pending` / `insert_erd_image`: Preserves ERD insertion locations and captions. When `insert_erd_image` receives a verified PNG inside the workspace, it computes available page width/height from section margins, preserves aspect ratio without overflowing the page width, embeds the PNG directly (never external image links), and records per-block embedding metadata. If an image is missing or invalid, it never fabricates an image and keeps the document in **Draft** status.

#### Supported IR Source Expressions

- Direct dot-paths into Design IR (`metadata.system_name`, `metadata.signoff.prepared_date`, `name`, `data_type`, `default`, `reason`, etc.).
- Read-only deterministic projections: `$index1`, `$table_key`, `$derived.data_type_with_length`, `$derived.nullable_flag`, `$derived.unique_flag`, `$derived.key_flag`, `$derived.column_description_with_notes`, `$derived.primary_key_summary`, `$derived.foreign_keys_summary`, `$derived.unique_constraints_summary`, `$derived.check_constraints_summary`, `$derived.all_constraints_summary`, `$derived.index_columns_summary`, `$derived.index_detail`, `$derived.partition_summary`, `$derived.functional_dependencies_summary`, `$derived.denormalization_summary`, `$derived.triggers_summary`, `$derived.findings_summary`.

### 2.3. Populate a Copy of the Template

```bash
<python-interpreter> "<skill-root>/scripts/build_docx.py" build --template <template.docx> --ir <design_ir.json> --mapping <document_mapping.json> --output <TKCSDL.docx> --workspace-root <work_dir> --report <build_report.json>
```

The builder automatically:
1. Validates Design IR with design-stage structural QA before modifying anything.
2. Verifies `template_content_sha256` against the actual template file (rejecting stale mappings).
3. Rejects any `--output` path that resolves to the source template.
4. Copies the template, resolves all element references before mutating XML, populates mapped content, flags Word fields for refresh on open when fields exist, saves through a same-directory temporary file and atomic replacement, and runs Document QA.

---

## 3. Required Content Coverage & Incompatible Templates

Map applicable Part 2 Design IR content supported by the template: document metadata, table catalog, table descriptions, columns (names, data types with length/precision/scale, nullability, defaults, descriptions), single and composite PKs/FKs, unique and check constraints, and justified indexes. Analyze normalization/performance internally as needed. Do not generate partitions or other deliverables solely to fill excluded Parts 3–7. Keep unresolved findings/assumptions in QA artifacts when they have no permitted Part 2 location.

- **Separate facts from technical design:** Keep unknown BA business facts and metadata distinct from technical choices. Design keys/indexes/partition with rationale; types/bounds/nullable remain strictly Sheet-owned (never guess missing field lengths—render unbounded Sheet types bare such as `VARCHAR`, and require explicit confirmation for any adjustment). Triggers always render as `N/A`. Unknown metadata can retain `chưa cấp`. Empty FK, Nullable and false/unknown Unique cells stay empty. For `Link ERD` slots, populate a real uploaded/shared URL when the companion `.drawio` ERD is uploaded, otherwise `N/A`.
- **Independent coverage enforcement:** `verify_docx` checks tables, columns, keys, descriptive constraints, indexes and partitions from the IR, independently of mapping. A CHECK is represented by its business description, not by printing SQL. If a machine expression has no safe business description, keep it in the IR and report its document description as unchecked; do not inject raw SQL to make QA green.
- **Incompatible or missing template locations:** Map required design content only into compatible existing Part 2 locations. Do not move it to Parts 3–7 to pass coverage. For indexes/partition with no compatible Part 2 location, retain IR and record optional unresolved mappings (`required: false`); other mandatory unmappable content uses `required: true`; report the blocker without silently dropping facts or expanding the requested scope.

---

## 4. Formatting Preservation & Known Limitations

- **Verified preserved (supported):** Paragraph styles (`<w:pPr>`), run formatting (`<w:rPr>`), inline page breaks, and tabs/soft breaks during token replacement, embedded drawings/logos, cloned table row styles/borders/shading, column widths (`<w:tblGrid>`), untouched merged cells and unambiguous horizontal merges on cloned rows, section dimensions/orientation/margins, headers/footers (including `different_first_page`), and untouched TOC content controls (`<w:sdt>`).
- **Explicit limitations (not performed by `python-docx`):**
  - `python-docx` does **not** recalculate Word pagination, page breaks, Table of Contents entries, List of Figures/Tables, or `PAGE`/`NUMPAGES` fields. (`<w:updateFields w:val="true"/>` is added so Word prompts to update fields upon opening.)
  - Complex nested tables inside repeating blocks, SmartArt, embedded OLE objects, and custom XML data bindings are not directly editable by the builder and must be reported as unsupported if targeted.

---

## 5. Draft Status & Document Verification

`draft` / `ready_for_review` are machine report statuses, never cover stamps. Before delivery inspect the first page, all excluded part bodies, the one complete ERD, type/length cells, Unique markers, concise PK/FK cells, trigger fallback, and empty index tables against the presentation rules above.

Run standalone verification anytime:

```bash
<python-interpreter> "<skill-root>/scripts/build_docx.py" verify --template <template.docx> --ir <design_ir.json> --mapping <document_mapping.json> --docx <TKCSDL.docx> --workspace-root <work_dir> --json
```

- Document QA is strictly separate from IR structural QA (`scripts/qa_check.py`).
- **Per-block ERD & artwork verification:** `verify_docx` verifies that every original image outside explicitly mapped ERD replacement/removal slots remains intact AND that every expected ERD PNG's SHA-256 is actually embedded in `<w:drawing>` relationships with the expected drawing count after explicit replacements—checking only that the DOCX contains an image is never sufficient.
- **Delivery gate (`draft` vs `ready_for_review`):** A generated DOCX transitions to **`ready_for_review`** ONLY when: (1) IR structural QA (`delivery` stage) and Document QA pass with zero errors, (2) all required IR content is verified present in the DOCX, (3) all required ERDs are embedded and `erd_policy.semantic_review_completed: true` is recorded after visual/semantic inspection, (4) `target_dbms` is known and supplied/confirmed, (5) no blocking IR findings remain, and (6) zero required unresolved mappings remain, and every rendered page of the exact output DOCX has been inspected. **`ready_for_review` does not mean approved or final delivery.**
- **Honest reporting:** Always distinguish `checked_artifacts` (DOCX readability, source template SHA-256 unchanged, independent IR-to-DOCX coverage, embedded ERD SHA-256 & drawing counts, repeating block counts, section geometry & headers/footers) from `not_checked` (visual layout rendering unless rendered and inspected via Word/LibreOffice, and Word pagination/TOC recalculation).
- **Update Mode safeguards:** When updating a previous TKCSDL DOCX, pass `--previous-docx <previous.docx>` and optional `mapping.update_context` (`previous_docx_sha256`, `preserved_manual_snippets`, `expected_revision_versions`, `baseline_complete`, `unresolved_destructive_changes`). `build_docx` refuses to overwrite either the original template or the previous DOCX, verifies manual snippet and revision history preservation, and forces **`draft`** whenever unresolved destructive changes, incomplete baseline reconstruction, or unsupported Word features exist (see [update-mode.md](./update-mode.md)).


## Extended mapping and verification contracts

Use `header:<section-index>:<default|first|even>:p:<index>` or the same
prefix plus `tbl:<index>:r<row>:c<col>` for story edits. Inspection returns
`stories` refs; linked stories share a part, so map each shared target once.
Body refs retain their original indices, resolved before mutation. Header/footer
page fields must remain fields; map only surrounding metadata tokens.

`repeat_block.item_operations` supports `set_table_cell` using relative
`tbl:0:r0:c1` as well as paragraph/row operations. `populate_table_rows` accepts
`sample_row_end` (inclusive original row index) to remove extra example rows.
Use explicit `remove_paragraph` / `remove_table_row` with original refs for other
samples; never remove section geometry or preserved history. Vertical merges
across repeated data rows require a separate block mapping and fail explicitly.
Do not target a data row that another operation replaces. Set each horizontally
merged logical cell once. Literal null renders as empty, not the word None; for
optional IR fields that may be omitted (such as `default`), pass
`"default_if_missing": ""` so absent values stay empty instead of falling back to
`chưa cấp`.

`insert_erd_image` requires a paragraph target and source path; source resolves
against workspace_root. Optional token, max_width_inches (within the actual
section/paragraph/cell width), and pending_text are supported. It replaces only
old drawings at that slot; unrelated cover artwork stays intact. Actual section,
PNG DPI, paragraph indents and line spacing are handled by the builder.

Column coverage is verified in each actual table detail block with exact column
cells and type cells; FK mappings are checked there too. Builder-generated table
blocks carry invisible bookmarks for scoping. Hand-authored documents need
identifiable dedicated table headings; ambiguous scope remains a QA error rather
than a global substring pass. Placeholders left in body/header/footer are errors.

Optional omissions use exact paths `tables[*].indexes`, `tables[*].partition`,
or `tables.<canonical-table-key>.indexes` / `.partition`, required false, and a
reason. These are the only optional design-content coverage exemptions.

For updates use the inspected previous DOCX as --template and --previous-docx.
Show changes and obtain confirmation before build. `update_context.confirmation`:

```json
{
  "approved_by": "actual user identity when known",
  "approval_reference": "reference to the actual confirmation in chat",
  "previous_docx_sha256": "SHA256 of previous DOCX",
  "proposed_ir_sha256": "compute_content_hash of complete proposed IR"
}
```

At least one real approval identity/reference is required. Never fill evidence
without an actual confirmation. Any source/design change invalidates approval.
Untouched body/header/footer blocks are independently checked for preservation.
Prior approvals/sign-off require explicit clearing operations in the change plan.

Building initially remains draft until all pages are rendered and inspected.
Record `mapping.document_review` only after that inspection, then run standalone
verify (do not rebuild, which would invalidate the reviewed file hash):

```json
{
  "completed": true,
  "renderer": "actual Word/LibreOffice renderer and version",
  "rendered_docx_sha256": "SHA256 of the exact inspected DOCX",
  "page_count": 2,
  "reviewed_pages": [1, 2]
}
```

These fields record agent review evidence, not cryptographic proof of visual
quality. Never create them from a successful structural check. No renderer means
draft and explicit unchecked layout, without adding a draft label to the cover.


Semantic design review is also a separate gate. After reviewing business FDs/3NF,
keys, input fidelity, indexes/partition rationale and unresolved decisions, record
`mapping.design_review: {"completed": true, "reviewed_ir_sha256": "<compute_content_hash(ir)>"}`.
Changing the IR invalidates this record; structural QA cannot supply it.
For updates the rendered-document review must additionally record
`previous_approvals_cleared: true` only after inspecting/clearing prior sign-off.
This review is bound to the exact output DOCX hash. Untouched rows/cells within
otherwise modified tables are checked too; a mapped cell is not permission to
replace the rest of its table.

To compute the proposed IR/review hash without custom Python glue:

```
<python> "<skill-root>/scripts/ir_utils.py" hash --input <ir.json>
```
