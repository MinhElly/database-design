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
├── pyproject.toml                       # Project metadata, dependency specs, pytest & ruff config (not a site-packages wheel)
├── requirements.txt                     # Python runtime dependencies only (used when installing the Skill)
├── requirements-dev.txt                 # Development & test dependencies (includes requirements.txt + pytest, ruff)
├── .gitignore                           # Excludes internal templates, workbooks, ERDs, local configs & outputs
├── assets/
│   ├── README.md                        # Asset & runtime internal template policy
│   ├── ir.schema.json                   # Unified Design IR JSON Schema (v1.1.0)
│   └── brand-profile.example.json       # Optional example ERD styling tokens
├── references/
│   ├── input-schema.md                  # Raw Input JSON contract & AI workbook/mockup interpretation guide
│   ├── rules-3nf.md                     # Candidate key, functional dependency & 3NF rules (R3NF-*)
│   ├── rules-performance.md             # Context-aware DBMS, index, partition & naming rules (RPERF-*, RNAME-*)
│   ├── rules-erd-partition.md           # One complete overall ERD, reuse & diagram-design usage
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

This Skill uses the **Portable Skill Directory + Python Runtime Dependencies** model:

- The Skill directory itself (`SKILL.md`, `scripts/`, `references/`, `assets/`, `requirements.txt`) is self-contained and invoked directly from any project workspace via `<python-interpreter> "<skill-root>/scripts/<script>.py" ...`.
- **Role of `pyproject.toml`:** `pyproject.toml` defines project metadata, dependency specifications, `pytest`, and `ruff` settings. Do **not** run `pip install .` expecting it to install the Skill—installing `scripts/` into `site-packages` is intentionally unsupported because it risks colliding with a project's own `scripts/` package and breaks relative resolution of `assets/ir.schema.json`.
- **Runtime vs. Dev dependencies:** End users only need `requirements.txt` (4 runtime packages). Contributors running tests and linting install `requirements-dev.txt`.

### 1. Python 3.10+ Runtime Dependencies

Create or select a Python 3.10+ virtual environment and install only the runtime dependencies (`jsonschema`, `openpyxl`, `python-docx`, `Pillow`):

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS:        source .venv/bin/activate
python -m pip install -r "<skill-root>/requirements.txt"
```

*(For contributors working inside this repository, install development tools via `pip install -r requirements-dev.txt`.)*

### 2. Optional ERD Rendering Prerequisites

- **External `diagram-design` skill** (verified with `v2.6`):
  ```bash
  npx skills add cathrynlavery/diagram-design -g -y
  ```
- **Playwright + Chromium** (required only for `diagram-design`'s `export_png.py`; pre-install before running inside network-restricted agent sandboxes):
  ```bash
  pip install playwright
  python -m playwright install chromium
  ```

---

## Multi-Agent Installation

Install a **clean** copy of the `database-design` directory (keeping the folder name `database-design` to match `name: database-design` in `SKILL.md`) into the discovery path of your target AI Agent. One repository and one `SKILL.md` serve all platforms. Discovery paths and activation below were checked against official documentation on 2026-12-07; end-to-end agent runtimes remain NOT VERIFIED. The same `.agents/skills/` directory can serve Codex and Gemini; Claude Code uses `.claude/skills/`.

### Install in this project or another local project

From this repository root, run the standard-library-only installer:

```powershell
python install_skill.py --project-root .
python install_skill.py --project-root . --check
# After changing source files, refresh the unedited managed installation:
python install_skill.py --project-root . --refresh
```

For another project, pass its actual existing directory to `--project-root`; the installer also works when invoked by its absolute file path from another CWD. It creates:

```text
<project>/
├── .agents/skills/database-design/          # Clean shared snapshot: Codex + Gemini
├── .agents/skills/.database-design-install.json  # Local ownership/hash record
└── .claude/skills/database-design           # Directory link to the shared snapshot
```

The Claude directory is a relative symlink, or an NTFS junction on Windows when symlink privileges are unavailable. It points to the clean snapshot, never the complete source repository. Gemini uses the documented `.agents/skills` alias, so a second `.gemini/skills` copy is unnecessary. Only the root `SKILL.md`, `scripts/`, `references/`, and `assets/` are edited as source; generated installation paths are ignored by Git.

The installer copies the exact 18-file distribution allowlist, installs no dependencies or Agent CLI, and changes no user/global configuration. It refuses foreign installations, linked source files, outside-project destinations, and refreshes that would overwrite local edits or unlisted files. `--check` only reads files and detects stale snapshots. Rerunning an unchanged install is safe; a failed link creation can be retried after resolving the reported environment error. Do not edit the generated copy: edit source and run `--refresh`.

Create/select the project's Python environment and install runtime dependencies from the shared copy:

```powershell
python -m venv .venv # only when this project does not already have a suitable environment
.\.venv\Scripts\python.exe -m pip install -r .agents/skills/database-design/requirements.txt
.\.venv\Scripts\python.exe .agents/skills/database-design/scripts/qa_check.py --help
```

Start a new Agent session in the target project so discovery can pick up the installation. In Codex invoke `$database-design`; in Claude Code invoke `/database-design`; in Gemini use `/skills reload`, check `/skills list`, then ask it to use `database-design` and approve activation. Discovery and Python CLI smoke tests do not establish successful business end-to-end execution; that also needs the runtime internal template and authorized inputs. No internal template is installed.

### Claude Code

- **Official docs:** [Claude Code skills](https://code.claude.com/docs/en/skills)
- **Project scope:** `<project>/.claude/skills/database-design/`
- **User scope:** `~/.claude/skills/database-design/` (Windows: `%USERPROFILE%\.claude\skills\database-design\`)
- **Discovery:** Claude Code scans project and user skill directories at session start and loads `SKILL.md` frontmatter (`name`, `description`) via Progressive Disclosure.
- **Invocation:** Automatic when your prompt matches the skill description, or explicit via `/database-design`.
- **Python dependencies:** Install `<skill-root>/requirements.txt` into the Python 3.10+ interpreter or virtual environment accessible to Claude Code's shell tool.

### OpenAI Codex

- **Official docs:** [Codex skills](https://developers.openai.com/codex/skills/) (redirects to [Build skills](https://learn.chatgpt.com/docs/build-skills))
- **Project scope:** `<project>/.agents/skills/database-design/` (Codex scans from the current working directory up to the repository root)
- **User scope:** `~/.agents/skills/database-design/` (Windows: `%USERPROFILE%\.agents\skills\database-design\`). This is the user discovery location documented by current Codex docs; do not assume `$CODEX_HOME/skills` is equivalent across versions.
- **Discovery:** Codex indexes `SKILL.md` frontmatter at startup and loads the full body and references on demand.
- **Invocation:** Automatic (implicit) when relevant to the task, or explicit via `$database-design`.
- **Python dependencies & sandbox:** Network access depends on the configured Codex sandbox policy—install `<skill-root>/requirements.txt` (and Playwright/Chromium if rendering ERDs) into the environment before running inside the sandbox.

### Gemini CLI

- **Official docs:** [Gemini CLI skills](https://geminicli.com/docs/cli/skills/)
- **Project scope:** `<project>/.gemini/skills/database-design/` or `<project>/.agents/skills/database-design/` (workspace scope has highest precedence)
- **User scope:** `~/.gemini/skills/database-design/` or `~/.agents/skills/database-design/`
- **Discovery & activation:** Gemini CLI loads skill names and descriptions at startup. When a task matches, it calls `activate_skill` and **prompts you for explicit consent** before injecting `SKILL.md` and unlocking the skill directory inside its sandbox path boundaries.
- **Invocation:** Ask Gemini to use `database-design` for the task, then approve the `activate_skill` prompt. Use `/skills list` to check discovery and `/skills reload` after installing a new directory. Skill activation consent does not replace shell execution permissions.
- **External `diagram-design` note:** If rendering ERDs, install `diagram-design` in a discovered skills directory as well so Gemini CLI can request separate activation consent for it.
- **Python dependencies:** Install `<skill-root>/requirements.txt` into the Python 3.10+ environment used by Gemini CLI's shell execution tool.

### Clean Skill Distribution & Security Hygiene

When installing or sharing this Skill across projects, export **only** the allowlisted tracked files (never copy an unfiltered local working directory):

- **Allowed files to distribute:**
  - `SKILL.md`
  - `requirements.txt`
  - `README.md` (optional)
  - `assets/README.md`, `assets/ir.schema.json`, `assets/brand-profile.example.json`
  - `references/` (`input-schema.md`, `rules-3nf.md`, `rules-performance.md`, `rules-erd-partition.md`, `doc-structure.md`, `update-mode.md`)
  - `scripts/` (`__init__.py`, `ir_utils.py`, `parse_input.py`, `qa_check.py`, `diff_ir.py`, `build_docx.py` — exclude `__pycache__/`)
- **NEVER distribute:**
  - Internal DOCX templates (`*.docx`, `*.doc`, `*.dotx`)
  - Real `Input CSDL` business workbooks (`*.xlsx`, `*.xlsm`, `*.xls`, `*.csv`)
  - Confidential UI mockups, previous TKCSDL DOCX files, or run outputs (`output/`, `diagrams/`, `raw_input.json`, `design_ir.json`, `document_mapping.json`)
  - Local environments, caches, Git metadata, or secrets (`.venv/`, `.git/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.idea/`, `.env`, `assets/brand-profile.json`)
- **Clean export of reviewed working-tree files (PowerShell):** resolve `$sourceSkill` and `$targetSkill` to actual paths. Use a new destination; do not copy whole directories. The exact file list excludes unlisted files even inside `scripts/`, `references/`, and `assets/`. Each source must be a regular, non-linked tracked file; review its contents before sharing.
  ```powershell
  $sourceSkill = (Resolve-Path "<source-skill-root>").Path
  $targetSkill = "<project>/.agents/skills/database-design" # choose the platform/scope above
  $skillFiles = @(
    "SKILL.md", "README.md", "requirements.txt",
    "assets/README.md", "assets/ir.schema.json", "assets/brand-profile.example.json",
    "references/input-schema.md", "references/rules-3nf.md",
    "references/rules-performance.md", "references/rules-erd-partition.md",
    "references/doc-structure.md", "references/update-mode.md",
    "scripts/__init__.py", "scripts/ir_utils.py", "scripts/parse_input.py",
    "scripts/qa_check.py", "scripts/diff_ir.py", "scripts/build_docx.py"
  )
  git -C "$sourceSkill" ls-files --error-unmatch -- $skillFiles
  if ($LASTEXITCODE -ne 0) { throw "Untracked distribution source" }
  if (Test-Path -LiteralPath $targetSkill) { throw "Use a new destination" }
  foreach ($relativeFile in $skillFiles) {
    $sourceFile = Join-Path $sourceSkill $relativeFile
    $targetFile = Join-Path $targetSkill $relativeFile
    New-Item -ItemType Directory -Force -Path (Split-Path $targetFile) | Out-Null
    Copy-Item -LiteralPath $sourceFile -Destination $targetFile
  }
  Get-ChildItem -LiteralPath $targetSkill -Recurse -File | Select-Object FullName
  ```
  For a committed release, `git archive` may export the same explicit file list from a reviewed commit. `HEAD` does **not** include uncommitted Phase 2 fixes. Never archive entire directories or the repository without checking the complete exported manifest.
- **Install dependencies after export:** create a project virtual environment with `python -m venv .venv`; on Windows run `.\.venv\Scripts\python.exe -m pip install -r "<actual-skill-root>/requirements.txt"`; on Linux/macOS run `.venv/bin/python -m pip install -r "<actual-skill-root>/requirements.txt"`. Use that interpreter's absolute path for every bundled CLI on all three platforms. No global configuration change is required.
- **Runtime internal template policy:** Internal DOCX templates must always be supplied by the user at runtime. Never bundle corporate templates inside the distributed Skill directory and never generate a replacement template when one is missing.

---

## Output Behavior & Status Gates

- **TKCSDL scope:** Develop only Part 2. Retain Parts 3–7 with only `N/A` in their bodies; do not interpret those part numbers as workflow steps.
- **BA-to-design responsibility:** BA workbooks supply business requirements, not a finished physical schema. The Skill selects types/bounds, PK/FK, justified indexes and whether partitioning is needed, with proposed decisions and rationale in the IR. Only genuinely unknown organizational metadata uses `chưa cấp`; missing tuning details are design work.
- **Presentation:** No draft label on the first page. Nullable is N only for explicit BA Required/NOT NULL evidence (`input_required`), otherwise empty. No FK means an empty FK value. Unique is X for designed single-column uniqueness, empty otherwise. No source paragraph above each table and no raw CHECK/UNIQUE SQL under tables. Keep machine constraints/traceability in IR/QA. Unsettled triggers use N/A; unused index rows stay empty.
- **Change log:** First row is `Tạo mới`, with origin/old version N/A and no version in the description. Updates preserve prior rows and append `Chỉnh sửa` plus a bullet for each concrete change. Use the actual operation date in the user's timezone; do not invent document versions or sign-off details.
- **ERD:** One complete overall Level 1 `db-schema` diagram, final designed type bounds, PK/FK and clear relationship cardinality/optionality. Use Word-template colors and unchanged page size/orientation; no foldouts. Template changes require user approval before modification.

- **Never overwrites source files:** Output DOCX files are always generated from a copy of the supplied internal template (or previous document copy in Update Mode).
- **Status distinction:**
  - Status values below belong in QA reports and delivery messages, never as cover stamps.
  - **`draft`:** Assigned automatically whenever blocking errors, unapproved destructive changes, incomplete baseline reconstruction, pending/unreviewed ERDs, unknown `target_dbms`, unsupported Word collaboration features, or unresolved mappings remain.
  - **`ready_for_review`:** Assigned only when all deterministic IR, ERD artifact, semantic review, manual-preservation, and DOCX coverage gates pass. Does **not** imply human approval or visual sign-off without inspecting rendered Word pages.
- **Privacy & Git hygiene:** Never commit internal `.docx` templates, real `Input CSDL` `.xlsx` files, previous TKCSDL documents, runtime mappings, or generated ERDs/DOCX outputs (`.gitignore` excludes them by default).

---

## Verification Commands

```bash
# Full automated test suite & linter (from repository root, with requirements-dev.txt installed)
python -m pytest -v
ruff check .

# Portable direct CLI invocation (works from any project workspace CWD)
<python-interpreter> "<skill-root>/scripts/parse_input.py" --input input.xlsx --output raw_input.json
<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir design_ir.json --stage design
<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir design_ir.json --stage delivery --check-erd-artifacts --workspace-root <work_dir>
<python-interpreter> "<skill-root>/scripts/diff_ir.py" --previous prev_ir.json --current curr_ir.json --scope partial --output diff.json
<python-interpreter> "<skill-root>/scripts/build_docx.py" inspect --template template.docx --output template_structure.json
<python-interpreter> "<skill-root>/scripts/build_docx.py" build --template template.docx --ir design_ir.json --mapping mapping.json --workspace-root <work_dir> --output TKCSDL.docx
<python-interpreter> "<skill-root>/scripts/build_docx.py" verify --template template.docx --ir design_ir.json --mapping mapping.json --workspace-root <work_dir> --docx TKCSDL.docx --json

# Backward-compatible module invocation (from repository root)
python -m scripts.qa_check --ir tests/fixtures/sample_ir.json --stage delivery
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
