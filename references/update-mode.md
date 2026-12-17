# Update Mode — Baseline Reconstruction, Structural Diff & Safe Preservation

This reference guides **Step 1 (Understand)** through **Step 6 (Review)** when updating an existing **TKCSDL `.docx`** rather than creating a new specification from scratch. Update Mode shares the same six-step workflow as Create Mode.

Apply the output conventions in [output-contract.md](output-contract.md): only document Part 2 is developed; Parts 3–7 contain `N/A`; the cover has no draft label and unsupplied metadata is `chưa cấp`. These explicit changes supersede preservation of old/sample text in excluded parts. Keep the previous source unchanged and reconstruct its full baseline separately; do not silently discard source facts to pass document QA.

---

## 1. Triggers & Inputs

Activate Update Mode whenever the user supplies a previous TKCSDL `.docx` to update based on new Input CSDL workbooks, mockups, or change requests.

- **Required:** Previous TKCSDL `.docx`, runtime internal DOCX template (mandatory), and updated standard Input CSDL workbook.
- **Optional:** Previous Design IR JSON (when available), UI mockups, explicit rename confirmation list, and previously rendered ERD artifacts.
- **Never** overwrite the previous TKCSDL `.docx` or the original internal template.

---

## 2. Baseline Handling (Two Scenarios)

### Scenario A — Previous Design IR Is Available

1. Validate the previous IR with `<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <previous_ir.json> --stage design`.
2. Inspect the supplied previous TKCSDL `.docx` via `<python-interpreter> "<skill-root>/scripts/build_docx.py" inspect` and verify that the previous IR accurately matches the supplied document's version and tables. Never blindly trust stale or mismatched IRs.
3. Preserve verified stable table/column identifiers.

### Scenario B — Only Previous TKCSDL DOCX Is Available

1. Inspect the previous `.docx` via:
   ```bash
   <python-interpreter> "<skill-root>/scripts/build_docx.py" inspect --template <previous_tkcsdl.docx> --output prev_doc_structure.json
   ```
   (No embedded IR, special bookmarks, or Skill-generated metadata are required.)
2. Reconstruct a baseline Design IR semantically from the inspected paragraphs and tables (tables, columns, types, nullability, PK/FK/unique/check constraints, indexes, partitions, ERDs, revision history, and manual notes).
3. Attach `sources` entries (`source_type: "prev_docx"`, `file`, `location` referencing section/paragraph/table/cell) and distinguish explicit facts (`status: "confirmed"`) from inferred items (`status: "inferred"`).
4. Record any unparseable sections, ambiguous tables, or unsupported Word features (`unsupported_features`: tracked changes, Word comments, embedded OLE objects) explicitly. If baseline reconstruction is incomplete, set `update_context.baseline_complete: false`, preserve original document content, and keep the updated deliverable in **`draft`** status.
5. Validate the reconstructed baseline IR with `scripts/qa_check.py --stage design` before diffing.

---

## 3. Three Distinct Representations & Input Scope Safeguards

Never confuse a partial update candidate with the complete target database design. Maintain three distinct representations:

1. **Previous IR:** Verified baseline.
2. **Candidate IR / Proposed Changes:** New information extracted from updated inputs.
3. **Updated IR:** Complete resulting design after approved changes are merged while preserving unaffected baseline elements.

Explicitly classify `input_scope`:

| Scope | Meaning | Non-Negotiable Safeguard |
| :--- | :--- | :--- |
| **`partial`** | Input covers only a subset of modules/tables (`scoped_modules`, `scoped_tables`). | **Absence never implies deletion.** Preserve all out-of-scope tables, columns, notes, and diagrams untouched. |
| **`unknown`** | Input scope has not been confirmed. | **Absence never implies deletion.** Record absent baseline tables in `unresolved_changes` and ask the user to confirm scope. |
| **`full`** | Input represents the complete target schema. | Absence is **only a potential deletion candidate** (`table_removed_candidate` / `column_removed_candidate`, `confirmation_status: "pending_confirmation"`) until explicitly authorized. |

---

## 4. Semantic Matching, Confirmed Renames & Structural Diffing

Python **never** infers semantic renames. If the AI suspects a table or column rename, verify with evidence/user confirmation and pass explicit correspondences via `--renames <renames.json>`:
- `confirmed: true` → diffed as `table_renamed` / `column_renamed` and matched across baseline and current IR.
- `confirmed: false` → recorded in `unresolved_changes` as an ambiguous rename rather than treated as confirmed drop+add.

Run deterministic structural comparison via `scripts/diff_ir.py`:

```bash
<python-interpreter> "<skill-root>/scripts/diff_ir.py" --previous previous_ir.json --current updated_ir.json --scope partial [--renames renames.json] --output diff_report.json
```

`scripts/diff_ir.py` validates both IRs, compares collections order-insensitively while preserving **order-sensitive** structures (composite PK/FK column order, index column order, partition key order), distinguishes **metadata-only** changes from **physical schema** changes, discovers direct structural FK dependencies, and emits a deterministic `diff_report.json` (`diff_version: "1.0.0"`) compatible with `ir.diff`.

---

## 5. Impact Analysis & Destructive-Change Safeguards

Augment deterministic `diff_report.json` findings with AI impact analysis covering:
- Business rationale and breaking-change assessment (do not claim every detected change is breaking; evaluate context).
- Direct structural FK dependencies (from `structural_dependencies`) vs **potential application dependencies** (queries, views, procedures, services—explicitly noted as unverifiable from IR alone).
- Existing-data compatibility, backfill/migration considerations, 3NF implications, and index/partition impacts.

Flag destructive or potentially incompatible changes clearly (table/column drop or rename, type narrowing or reduced precision, nullable → `NOT NULL`, new `UNIQUE`/`CHECK` constraints, PK/FK changes, partition strategy changes). Never execute migrations or connect to production databases.

---

## 6. Preserving Manually Maintained Document Content

Previous TKCSDL documents often contain manually written business explanations, design rationale, implementation notes, approved exceptions, glossary entries, references, revision history, and custom sections outside Design IR.

Safe copy-based update strategy (reusing `scripts/build_docx.py`):
1. Identify managed DB design blocks separately from manually maintained content.
2. **Never** overwrite the previous `.docx` or the original internal template.
3. Populate a **copy of the previous `.docx`** after checking standard-template structure; use it as both --template and --previous-docx. If incompatible, stop and show the exact incompatibility rather than silently rebuilding and losing manual content.
4. **Clear prior approval/sign-off** so previous signatures/dates are never presented as approval of the new version. Display `chưa cấp` where new approval details have not been supplied; do not add a draft/unapproved cover stamp.
5. Report any unsupported Word features (`tracked_changes`, `word_comments`, `embedded_ole_objects`) or untransferable sections honestly and keep the deliverable in **`draft`** status.
6. Record key preserved manual snippets in `mapping.update_context.preserved_manual_snippets` so Document QA verifies zero silent content loss.

---

## 7. Revision History, Google Sheets Link & 3-Way Reconciliation

- **Google Sheets input (Viewer access & Read-Only Source Rule):** When the input is a Google Sheets URL under Viewer-only access, Google Drive's Version History API (`revisions.list`) is unavailable. Run `scripts/fetch_sheet.py` to fetch/ingest the `.xlsx` snapshot, extract any revision rows from the **Tổng quan / Overview** (or dedicated Revision Log) tab, and compare against any previously recorded `source_sheet` snapshot hash (`content_sha256`). Always disclose the Viewer limitation honestly; never fabricate Drive revision IDs or timestamps. **Even when Editor access exists, NEVER modify or write back to the source Google Sheet—always treat it as strictly read-only and report any discrepancies back to the user.**
- **3-way reconciliation before writing Bảng Ghi Nhận Thay Đổi:** Run `scripts/fetch_sheet.py reconcile` (or compare programmatically) across:
  1. **Sheet Revision Log (`Tổng quan` / Overview tab or dedicated changelog tab)** (plus Drive revisions only when Editor access is actually available).
  2. **Previous DOCX Revision History** (rows extracted from `prev_doc_structure.json`).
  3. **Actual Schema Diff** (`scripts/diff_ir.py` between baseline IR and updated IR).
  Surface any mismatches (e.g., `Tổng quan` lists newer versions not yet in the previous DOCX, or `diff_ir` found schema changes missing from `Tổng quan`) clearly to the user for confirmation without modifying the source Sheet.
- Preserve all existing revision history rows verbatim (using `populate_table_rows` with `preserve_existing_rows: true` when updating a copy of a prior document, or passing the full preserved `revision_history` array when populating from the template).
- **One corresponding row per entry (`Tổng quan` unification):** Under Viewer-only access (or whenever `Tổng quan` / Revision Log contains unsynced entries), append **one corresponding `Chỉnh sửa` (`M`) row per unsynced `Tổng quan` entry** (`build_revision_entries_from_sheet` in `scripts/fetch_sheet.py`), preserving each entry's version, date (falling back to the actual operation date in the user's timezone if missing), author/source, and description bullets, and cross-checking against `diff_ir`. When `diff_ir` detects schema changes with no new entry on `Tổng quan`, append a `Chỉnh sửa` (`M`) row with one actual change per bullet (e.g., `Bảng member thêm trường decision_date: ngày quyết định`) and report the missing log entry back to the user. Use confirmed old/new document versions when provided or present on `Tổng quan`, otherwise `N/A`; never manufacture a version, author or approval.
- In Create Mode, if `Tổng quan` / Revision Log contains revision rows, unify `revision_history` with `Tổng quan` (first row as `Tạo mới`, type `A`, `old_version: "N/A"`, `new_version` from `Tổng quan`; each subsequent row on `Tổng quan` as a corresponding `Chỉnh sửa`, type `M` row). When no in-sheet revision rows exist, the initial row is `Tạo mới` for both location and description, type `A`, with origin/old version `N/A` and new version `N/A` when no document version is supplied. Keep the description simply `Tạo mới`, without a version suffix. `build_revision_entry` in `scripts.ir_utils` and `build_revision_entries_from_sheet` in `scripts.fetch_sheet` construct these values without changing old rows.
- Keep **document version** (`metadata.version`), **Skill version** (`1.1.0-rc.1`), and **IR schema version** (`1.1.0`) clearly distinct.

---

## 8. Selective ERD Regeneration

The updated delivery has one overall `level: 1`, `diagram_type: "db-schema"` ERD rendered **only via the installed `diagram-design` skill**, with all fields, exact input/confirmed type bounds (unbounded Sheet types kept bare, e.g., `VARCHAR`), keys and clear cardinality/optionality, and no stubs—plus a regenerated companion editable `.drawio` file (`scripts/export_drawio.py`). Use the Word template's palette and unchanged page geometry. Replace legacy multi-diagram/foldout plans; do not enlarge the page. Reuse must include template palette and layout hashes. The legacy projection/diff helpers remain useful for baseline reconstruction.

Use the deterministic ERD fingerprinting helpers via `scripts.diff_ir.plan_selective_erd_updates(previous_ir, updated_ir, ...)` (which delegates to `project_erd_scope`, `compute_erd_fingerprint`, and `can_reuse_erd_artifact`):

- **Reuse** an ERD only when its fingerprint (tables, columns, keys, scope, brand/layout config, renderer version) is unchanged AND its PNG/spec artifacts exist and pass validation.
- **Regenerate** the single overall diagram whenever stale/missing/corrupt or the plan is legacy; never assume an old embedded image is current.
- Revalidate both reused and regenerated PNGs with `qa_check.py --stage delivery --check-erd-artifacts` before embedding via `scripts/build_docx.py`.

---

## 9. Updated Document QA & Delivery Gates

Run `scripts/build_docx.py build` / `verify` with `--previous-docx <previous_tkcsdl.docx>` and `mapping.update_context`:
- Verifies both the previous `.docx` and original internal template remain unchanged (SHA-256).
- Verifies all required Updated IR design content, preserved manual snippets (`DOCX-MANUAL-CONTENT-LOST`), expected revision history versions (`DOCX-REVISION-MISSING`), and embedded ERDs.
- Keeps `document_status = "draft"` whenever unresolved destructive/update changes (`ir.diff.unresolved_changes`), incomplete baseline reconstruction (`baseline_complete: false`), unsupported Word features, pending ERDs, or unknown DBMS remain.
- Continues distinguishing **`draft`**, **`ready_for_review`**, and **human-approved final delivery** (reporting visual DOCX rendering as unchecked unless actually rendered and inspected).


## Confirmation is required for every update

Build a concrete complete proposed IR and schema/document change summary first.
Ask the user to confirm before applying changes, even when all are additive.
Record actual approval evidence and previous DOCX/proposed IR hashes using the
confirmation contract in [doc-structure.md](doc-structure.md). This authorization
is specific to the shown update; changed files/IR require renewed confirmation.
Input type/nullable corrections also require confirmation. Do not infer approval
from `confirmed: true` in a rename specification or a broad update request.

Example renames.json:

```json
{
  "tables": [{"previous": "app.customer", "current": "app.client", "confirmed": true}],
  "columns": [{"table": "app.customer", "previous": "id", "current": "client_id", "confirmed": true}]
}
```

Column rename table keys refer to baseline tables. For partial input the diff
validator remaps preserved dependent FKs for confirmed renames; the agent must
merge those remapped references into the complete proposed IR as well. The diff
report is not a merged database design. Explicit --scoped-modules and
--scoped-tables lists document scope; they do not authorize deletion.

Destructive change approval must identify the affected changes in chat; record
approved_by/approval_reference on those changes and remove only the corresponding
resolved entries from unresolved_changes. A generic update confirmation is not
permission for an undisclosed destructive effect. Preserve original IR separately.
