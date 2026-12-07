# Database Design (`database-design`) — AI-First TKCSDL Skill

An AI-first Agent Skill (compliant with the [Agent Skills specification](https://agentskills.io/specification)) for designing relational databases and generating or updating **Database Design Specifications (TKCSDL / Thiết kế Cơ sở Dữ liệu)** in DOCX format using a mandatory internal Word template.

- **Skill Version:** `1.0.0-rc.1` (Python package PEP 440 version: `1.0.0rc1`)
- **Release Status:** `Ready for Internal Pilot` (mandatory human technical review required; not production-ready without human sign-off)
- **IR Schema Version:** `1.1.0` (versioned independently in [assets/ir.schema.json](./assets/ir.schema.json))

---

## Supported Modes & Inputs

| Mode | Required Inputs | Optional Inputs |
| :--- | :--- | :--- |
| **Create Mode** | Input CSDL Excel workbook (`.xlsx`/`.xlsm`) or structured business spec + **internal DOCX template** | UI mockups, target DBMS & version, workload/volume/retention estimates, naming conventions, brand profile |
| **Update Mode** | **Previous TKCSDL `.docx`** (manually authored or Skill-generated) + updated input + **internal DOCX template** + input scope (`full` / `partial` / `unknown`) | Previous Design IR JSON, UI mockups, explicit rename confirmations, cached ERD artifacts |

End users interact using natural-language requests—the AI Agent handles Raw Input JSON, Design IR, ERD specs/PNGs, document mappings, and QA checks automatically in a local working directory:

- *Create example:* `"Thiết kế CSDL từ Input Excel và mockup này, sử dụng template TKCSDL nội bộ."`
- *Update example:* `"Cập nhật tài liệu TKCSDL phiên bản trước theo Input thay đổi đính kèm."`

---

## Architecture

| Layer | Responsibilities |
| :--- | :--- |
| **AI Agent** ([SKILL.md](./SKILL.md) + [references/](./references/)) | Business requirement analysis, workbook/mockup interpretation, baseline reconstruction from manual DOCX, functional dependency & 3NF reasoning, context-aware index/partition design, semantic ERD grouping & visual review, runtime template mapping, and change impact analysis. |
| **Python Utilities** ([scripts/](./scripts/)) | Deterministic `.xlsx`/`.xlsm` extraction (`parse_input.py`), IR helpers & ERD fingerprinting (`ir_utils.py`), structural IR & PNG artifact QA (`qa_check.py`), structural IR diffing & selective ERD planning (`diff_ir.py`), and copy-based internal DOCX template inspection/population/QA (`build_docx.py`). |
| **External Skill** (`diagram-design`) | Editorial HTML/SVG ERD composition, geometry verification (`self_check.py`, `verify_geometry.py`), and SVG/PNG export (`export_svg.py`, `export_png.py`). |

---

## Repository Structure

```text
database-design/
├── SKILL.md                             # Concise AI-first Agent Skill manifest & unified 6-step workflow
├── README.md
├── pyproject.toml                       # Project metadata, runtime deps, pytest & ruff config
├── requirements.txt                     # Python runtime & dev dependencies
├── .gitignore                           # Excludes internal templates, workbooks, ERDs, local configs & outputs
├── assets/
│   ├── README.md                        # Asset & runtime internal template policy
│   ├── ir.schema.json                   # Unified Design IR JSON Schema (v1.1.0)
│   └── brand-profile.example.json       # Optional example ERD styling tokens
├── references/
│   ├── input-schema.md                  # Raw Input JSON contract & AI workbook/mockup interpretation guide
│   ├── rules-3nf.md                     # Candidate key, functional dependency & 3NF rules (R3NF-*)
│   ├── rules-performance.md             # Context-aware DBMS, index, partition & naming rules (RPERF-*, RNAME-*)
│   ├── rules-erd-partition.md           # Level 1/2 ERD decomposition, reuse & diagram-design v2.6 usage
│   ├── doc-structure.md                 # Runtime internal DOCX inspection, mapping & Document QA
│   └── update-mode.md                   # Baseline reconstruction, scope safeguards, diff & preservation rules
├── scripts/
│   ├── __init__.py
│   ├── ir_utils.py                      # IR JSON I/O, hashing, ERD scope projection & reuse helpers
│   ├── parse_input.py                   # Deterministic Excel extractor -> Raw Input JSON
│   ├── qa_check.py                      # Structural IR QA & Pillow PNG Artifact QA
│   ├── diff_ir.py                       # Structural IR diff, scope safeguards & selective ERD planner
│   └── build_docx.py                    # Internal DOCX template inspect, copy build, Update Mode & Document QA
└── tests/
    ├── __init__.py
    ├── test_ir_schema.py                # IR schema & structural QA tests
    ├── test_parse_input.py              # Deterministic Excel extraction & traceability tests
    ├── test_build_docx.py               # Synthetic DOCX inspect, build, formatting & Document QA tests
    ├── test_erd_integration.py          # ERD coverage, fingerprinting, Artifact QA & embedding tests
    ├── test_diff_ir.py                  # Structural IR diff, scope safeguards & Update Mode QA tests
    └── fixtures/
        ├── sample_ir.json               # Valid v1.1.0 Design IR fixture
        └── representative_design_ir.json # Sanitized AI-generated Design IR derived from workbook fixture
```

---

## Installation & Prerequisites

1. **Python 3.10+** and core runtime dependencies (`jsonschema`, `openpyxl`, `python-docx`, `Pillow`):
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS:        source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **External `diagram-design` skill** (verified with `v2.6`) for ERD rendering:
   ```bash
   npx skills add cathrynlavery/diagram-design -g -y
   ```
3. **Playwright + Chromium** (required only for `diagram-design`'s `export_png.py`):
   ```bash
   pip install playwright
   python -m playwright install chromium
   ```

---

## Output Behavior & Status Gates

- **Never overwrites source files:** Output DOCX files are always generated from a copy of the supplied internal template (or previous document copy in Update Mode).
- **Status distinction:**
  - **`draft`:** Assigned automatically whenever blocking errors, unapproved destructive changes, incomplete baseline reconstruction, pending/unreviewed ERDs, unknown `target_dbms`, unsupported Word collaboration features, or unresolved mappings remain.
  - **`ready_for_review`:** Assigned only when all deterministic IR, ERD artifact, semantic review, manual-preservation, and DOCX coverage gates pass. Does **not** imply human approval or visual sign-off without inspecting rendered Word pages.
- **Privacy & Git hygiene:** Never commit internal `.docx` templates, real `Input CSDL` `.xlsx` files, previous TKCSDL documents, runtime mappings, or generated ERDs/DOCX outputs (`.gitignore` excludes them by default).

---

## Verification Commands

```bash
# Full automated test suite & linter
python -m pytest -v
ruff check .

# Deterministic CLI utilities
python -m scripts.parse_input --input input.xlsx --output raw_input.json
python -m scripts.qa_check --ir tests/fixtures/sample_ir.json --stage delivery
python -m scripts.diff_ir --previous prev_ir.json --current curr_ir.json --scope partial --output diff.json
python -m scripts.build_docx inspect --template template.docx --output template_structure.json
python -m scripts.build_docx build --template template.docx --ir design_ir.json --mapping mapping.json --output TKCSDL.docx
python -m scripts.build_docx verify --template template.docx --ir design_ir.json --mapping mapping.json --docx TKCSDL.docx --json
```

---

## Known Limitations & Boundaries

Mandatory human technical review (DBA, BA, or solution architect) is required before any generated TKCSDL document is treated as final or approved.

### Verification & Governance Boundaries

- **Automated structural QA vs. semantic database design correctness:** Deterministic utilities (`qa_check.py`, `diff_ir.py`, `build_docx.py`) verify JSON Schema conformance, PK/FK/index/partition structural references, coverage, and PNG integrity. They do **not** prove 3NF, business functional dependencies, or workload-optimal indexing/partitioning—semantic correctness depends on AI reasoning plus mandatory human review.
- **Developer-orchestrated smoke tests vs. fresh-context autonomous Skill execution:** Full Create/Update end-to-end DOCX + ERD runs were verified through developer-orchestrated test harnesses, while fresh-context autonomous agent runs were verified through the Understand → Design → Validate (and Update Mode diff) stages. Autonomous end-to-end execution across arbitrary real internal templates requires pilot supervision.
- **Rendered ERDs vs. planned ERDs:** Listing diagrams in `ir.erd_diagrams` is only planning. Only exported, visually inspected PNGs verified by `qa_check.py --stage delivery --check-erd-artifacts` satisfy `ready_for_review`. (In 36-table/5-module scale evaluation, the Level 1 overview and dense Level 2 `sales` diagrams were rendered and visually inspected, while the remaining 4 module diagrams were structurally planned and validated in IR.)
- **Approval metadata vs. actual user authorization:** `approved_by` and `approval_reference` on destructive changes provide deterministic traceability checks, not cryptographic proof of human sign-off. Reviewers must explicitly verify and authorize destructive schema changes.
- **Synthetic mockup evaluation vs. real image-based mockup evaluation:** Mockup reconciliation was evaluated using sanitized structured screen specs rather than real UI screenshots or Figma exports; image-based mockup extraction depends on the host agent's vision capabilities and human confirmation.
- **`ready_for_review` vs. human-approved delivery:** `ready_for_review` means all deterministic IR, ERD artifact, semantic review, and DOCX coverage gates passed. It is **never** equivalent to human-approved production delivery.

### Technical & Environmental Limitations

- **Word field & pagination recalculation:** `python-docx` cannot recalculate Word Table of Contents entries, page numbers, or cross-references (`<w:updateFields w:val="true"/>` is enabled so Microsoft Word prompts to refresh fields upon opening).
- **Visual DOCX verification:** Inspecting rendered page breaks, margins, and table wrapping requires Microsoft Word or LibreOffice locally; without a local renderer, visual layout remains reported as `not_checked`. Template-inherited layout quirks (such as negative cell indents or missing `keep_with_next`) are preserved faithfully from the source template.
- **No Excel formula evaluation:** `parse_input.py` reads workbook values verbatim and warns on formula cells lacking cached values rather than evaluating formulas.
- **Unsupported Word collaboration features:** Tracked changes (`w:ins`/`w:del`), Word review comments (`w:commentReference`), and embedded OLE objects (`w:object`) are detected during inspection and force `draft` status rather than being silently dropped.
- **Legacy `.xls` workbooks:** `parse_input.py` supports OOXML `.xlsx`/`.xlsm` only; convert `.xls` files to `.xlsx` first.
- **Playwright browser missing:** If `export_png.py` reports a missing Chromium binary, run `python -m playwright install chromium` in the active Python environment.
