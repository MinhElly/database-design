# Internal pilot output contract

This is the single authority for output conventions, confirmed by the skill owner.
Other references describe mechanics, not different policy.

- Audience: Dev/SA performs final technical review; use is an internal pilot.
- Require standard BA Input CSDL (Excel `.xlsx`/`.xlsm` or Google Sheets link)
  and one standard internal Word template supplied at runtime. Always preserve
  raw BA input in `input_data_type`, `input_nullable`, `input_filter` with
  sources for traceability. **When designing under the standard internal
  Checklist (`design_context.standards_profile: "checklist"`), apply all
  `RCHK-*` Checklist alignments directly without pausing to ask for user
  confirmation** (naming, PK `id UUID`, `status` + 4 audit columns, logical FK
  + `idx_<col>`, standard types/bounds such as `SMALLINT` for years,
  `DECIMAL(19,4)` for money, and right-sized `CHAR`/`VARCHAR` lengths) and
  summarize the adjustments in the final chat response for Dev/SA review.
  Outside checklist mode (`standards_profile` not `"checklist"`), keep unbounded
  Sheet types bare as-is (e.g. `VARCHAR`, never `VARCHAR(255)` or
  `VARCHAR(chưa cấp)`) and require explicit `input_adjustment_approval` before
  changing input type, bound, or explicit `input_nullable`
  (`QA-INPUT-ADJUSTMENT` / `QA-INPUT-BOUND-FABRICATED`). UI filter meaning is
  tentative; ask only if its interpretation materially changes the business
  design.
- No default DBMS is selected. Keep null/unknown, do portable analysis, and ask
  when DBMS-dependent choices must be settled. Unknown DBMS keeps delivery draft.
- Deliver **one completed `.docx`** plus **one companion editable `.drawio` ERD
  file** (e.g. `<doc_name>_erd.drawio`) in the output folder so the ERD can be
  edited independently later. Intermediate JSON, QA reports, and `diagram-design`
  HTML/SVG/PNG intermediates stay in the internal work directory outside Git.
- Develop only Part 2. Preserve cover and Part 1 structure without new analysis,
  except align Part 1's overview list for excluded Parts 3–7 (including Part 5)
  to `N/A` so Part 1 matches the document scope. Retain Parts 3–7
  headings/numbering, clearing sample/old bodies to `N/A` and removing sample
  sub-headings (e.g. Heading 2 placeholders) so `N/A` does not enter the TOC.
  Never move design content there. If Part 2 has no index/partition slot, retain
  the design in IR/QA as an optional unresolved mapping and disclose the
  omission in chat. This alone is not a blocker; do not add a template slot
  without approval.
- Cover: no draft/watermark/approval labels. Use `chưa cấp` only for unknown
  organizational metadata; never invent people, dates, codes or approvals.
- Revision table: unify with the input Sheet's **Tổng quan / Overview** (or
  Revision Log) tab when present. In Create mode without in-sheet revision
  rows: `Tạo mới` location/description, type A, origin and old version N/A;
  unknown new version N/A. When Create mode has revision rows on **Tổng quan**,
  record one corresponding row per entry (first row `Tạo mới`, type A, old
  version N/A, new version from `Tổng quan`; each subsequent row as `Chỉnh sửa`,
  type M with its corresponding version/date/description). In Update mode:
  preserve previous DOCX history and append **one corresponding `Chỉnh sửa`
  (type M) row per unsynced entry** from the **Tổng quan / Overview** (or
  Revision Log) tab, using operation date in the user's timezone when an entry
  lacks a date. Always reconcile the Sheet's **Tổng quan / Revision Log** tab
  (and Google Drive revisions only when Editor access exists), the previous
  DOCX's revision table, and the actual `diff_ir` schema changes; **never
  modify or write back to the source Google Sheet even when Editor access
  exists—always report any discrepancies back to the user.** Under Viewer-only
  access, disclose clearly that Google Drive Version History API is inaccessible
  and never fabricate revision IDs or timestamps. Workbook versions are not
  automatically document versions unless aligned with the **Tổng quan** log.
- One overall level 1 `db-schema` ERD rendered **only by the installed
  `diagram-design` skill** (no custom/fallback ERD renderer) with every
  table/column, exact input/confirmed type bounds (unbounded Sheet types kept
  bare, e.g. `VARCHAR`), PK/FK and column relationship. Show cardinality,
  optionality and known ON DELETE/ON UPDATE. Use template palette and
  proportional fit within unchanged page geometry. Export a companion editable
  `.drawio` file via `scripts/export_drawio.py` alongside the DOCX. If the
  template includes an ERD link field (e.g. `Link ERD: {{erd_link}}`), populate
  it with an actual uploaded/shared ERD link when available, otherwise set it to
  `N/A` (never fabricate a link). Keep zoomable internal source and disclose zoom
  needs. Never crop, omit fields, split diagrams or enlarge the Word page without
  approval.
- Table details: no source citations or assumption paragraphs above tables.
  Keep rationale/traceability internally; explain material assumptions in chat.
- PK cells: ordered field names only. FK cells: ordered source -> target.column
  mappings only (append `[logic - không FK constraint]` when `logical_only: true`
  per Checklist #20, and ensure every FK column carries `idx_<col>` in Indexes);
  no FK means empty. No raw SQL CHECK/UNIQUE or constraint names
  beneath tables. Single-column uniqueness uses X; composite rules use concise
  business prose in the existing Constraint location. No redundant UNIQUE for PK.
- Nullable prints N only for explicit BA required/NOT NULL (input_required true),
  otherwise empty, never Y. Physical nullable follows input or Checklist-aligned
  design. False/unknown Unique stays empty. Native fixed types have no
  artificial lengths. Under `standards_profile: "checklist"`, right-sized
  `CHAR`/`VARCHAR` lengths and standard types (`DECIMAL(19,4)`, `SMALLINT`,
  `UUID`) are applied directly without re-asking; outside checklist mode,
  unbounded Sheet types stay bare as supplied unless approved via
  `input_adjustment_approval`.
- Triggers: do not infer or propose triggers; always output exactly `N/A`.
- Indexes: justified actual entries only. No entries means retain headers/table
  and clear all data cells including numbering; no explanatory or N/A rows.
- Before every update, show concrete changes and ask for confirmation, including
  non-destructive changes. Preserve untouched manual content. Destructive changes
  also need explicit approval of their effects, not an AI-set confirmed flag.
- draft/ready_for_review belong in QA/chat, never cover stamps. Optional unresolved
  mappings are warnings. Required missing content, unknown DBMS, pending approvals,
  incomplete baseline, structural/semantic errors, stale ERD or missing rendered
  page inspection keep draft. Renderer unavailable permits draft delivery with an
  explicit limitation. Human final approval is separate from ready_for_review.
