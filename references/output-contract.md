# Internal pilot output contract

This is the single authority for output conventions, confirmed by the skill owner.
Other references describe mechanics, not different policy.

- Audience: Dev/SA performs final technical review; use is an internal pilot.
- Require standard BA Input CSDL Excel and one standard internal Word template
  supplied at runtime. Type/bounds, nullable and filter come from input. Preserve
  originals in input_data_type, input_nullable, input_filter with sources. For
  unbounded BA types (e.g. `VARCHAR`, `DECIMAL`), the designer may supply
  missing bounds with `status: "proposed"` and `design_rationale` (surfaces as a
  QA warning `QA-INPUT-BOUND-PROPOSED` and must be disclosed in chat for Dev/SA
  review). Changing an explicitly supplied BA type, supplied bound, or explicit
  `input_nullable` requires user confirmation before applying, recorded in
  `input_adjustment_approval`. Ask to adjust nullable when incompatible with a
  selected PK. UI filter meaning is tentative; ask if its interpretation
  materially changes the design.
- No default DBMS is selected. Keep null/unknown, do portable analysis, and ask
  when DBMS-dependent choices must be settled. Unknown DBMS keeps delivery draft.
- Deliver exactly one .docx. Intermediate JSON, reports, HTML/SVG and PNG stay in
  the internal work directory outside Git; do not deliver companion files.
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
- Revision table: create = `Tạo mới` location/description, type A, origin and old
  version N/A; unknown new version N/A. Updates preserve history and append
  `Chỉnh sửa`, type M, one actual change per bullet. Use operation date in the
  user's timezone. Workbook versions are not automatically document versions.
- One overall level 1 db-schema ERD with every table/column, final input/confirmed
  or proposed type bounds, PK/FK and column relationship. Show cardinality,
  optionality and known ON DELETE/ON UPDATE. Use template palette and
  proportional fit within unchanged page geometry. If the template includes an
  ERD link field (e.g. `Link ERD: {{erd_link}}`), set it to `N/A`. Keep zoomable
  internal source and disclose zoom needs. Never crop, omit fields, split
  diagrams or enlarge the Word page without approval.
- Table details: no source citations or assumption paragraphs above tables.
  Keep rationale/traceability internally; explain material assumptions in chat.
- PK cells: ordered field names only. FK cells: ordered source -> target.column
  mappings only; no FK means empty. No raw SQL CHECK/UNIQUE or constraint names
  beneath tables. Single-column uniqueness uses X; composite rules use concise
  business prose in the existing Constraint location. No redundant UNIQUE for PK.
- Nullable prints N only for explicit BA required/NOT NULL (input_required true),
  otherwise empty, never Y. Physical nullable follows input/confirmed adjustment.
  False/unknown Unique stays empty. Native fixed types have no artificial lengths;
  missing bounds on an unbounded BA type may be proposed with `status: "proposed"`
  and rationale (QA warning) and disclosed in chat, while altering explicit BA
  bounds requires confirmed approval.
- Triggers: confirmed definitions only, otherwise exactly N/A.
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
