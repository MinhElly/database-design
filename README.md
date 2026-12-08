# Database Design — Internal pilot for Dev/SA

Design a relational schema from the standard Input CSDL Excel workbook and create
or update one TKCSDL `.docx` using the supplied standard internal Word template.
Developers/solution architects review the final design. This is an internal pilot,
not a claim of autonomous compatibility with arbitrary corporate templates.

The authoritative requirements are in
[references/output-contract.md](references/output-contract.md). Entry point:
[SKILL.md](SKILL.md). Python scripts perform deterministic extraction, structural
validation, diffing, artifact checks and copy-based Word population; the agent
performs semantic design, template mapping and actual visual review.

## Inputs and output

Require the standard Input CSDL `.xlsx`/`.xlsm` and standard internal `.docx`
template at runtime. Updates also require previous DOCX and confirmed input scope.
Do not distribute corporate templates, actual workbooks or generated documents.

Types/bounds, nullable and UI filter flags come from input. Missing bounds on
unbounded BA types (`VARCHAR`, `DECIMAL`) may be filled as `proposed` (with QA
warning and chat disclosure); altering explicit input types, bounds or nullable
requires confirmation. The agent designs keys, constraints and justified
indexes/partition. There is no default DBMS. Keep unknown and ask when a
DBMS-dependent decision is needed. Every update requires confirmation of the
concrete change summary before application. Keep unaffected design and manual
document content.

Only Part 2 is developed; Parts 3–7 retain headings and contain `N/A` (with Part
1's overview list aligned so Part 5 also states `N/A`, and any template ERD link
slot set to `N/A`). Produce one full column-level ERD in the template palette on
unchanged Word page geometry. Dense models may require zoom. Prefer diagram-design
with explicit task-local density exceptions; a suitable available local fallback
is authorized.

Deliver only the DOCX. IR, diffs, mapping, renderer source/PNG and QA remain internal
outside Git. Optional index/partition without a Part 2 slot stays in IR/QA and is
disclosed in chat. Unknown DBMS or absent rendered-page inspection means draft.
ready_for_review is never final Dev/SA approval.

## Installation

Python 3.10+ is required. The standard-library installer copies an exact allowlist,
never the whole working tree. It creates a shared Codex/Gemini snapshot at
`.agents/skills/database-design` and a Claude discovery link or managed copy at
`.claude/skills/database-design`. It installs no Agent CLI or Python dependencies.

Run from the source checkout or by absolute path:

```
python install_skill.py --project-root <existing-project>
python install_skill.py --project-root <existing-project> --check
python install_skill.py --project-root <existing-project> --refresh
python install_skill.py --project-root <existing-project> --uninstall
python install_skill.py --scope user
python install_skill.py --scope user --check
python install_skill.py --scope user --refresh
python install_skill.py --scope user --uninstall
```

User scope uses the same discovery layout under the user's home. `--copy-claude`
(alias `--copy`) explicitly avoids links for a new install. Otherwise try a relative
symlink, then Windows junction; if unavailable, automatically copy the clean
snapshot and report the link error. Refresh/check/uninstall recognize the managed
copy. Local edits, foreign installations, unlisted files and escaping links are
preserved and reported; uninstall never deletes an unowned installation. Edit
source and refresh, rather than editing the generated installation.

Install runtime dependencies into the project's existing Python environment, or
create a virtual environment. Windows example:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .agents/skills/database-design/requirements.txt
.\.venv\Scripts\python.exe .agents/skills/database-design/scripts/qa_check.py --help
```

POSIX example:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r .agents/skills/database-design/requirements.txt
.venv/bin/python .agents/skills/database-design/scripts/qa_check.py --help
```

Start a fresh Agent session after installation; use `$database-design` in Codex,
`/database-design` in Claude Code, or request `database-design` activation in Gemini
CLI / Antigravity (both discover `.agents/skills/database-design`). Host permissions
and activation prompts still apply.

### Quickstart for pilot testers

1. Clone this repository and install the Skill into your target project (or `--scope user`
   to share across projects):
   ```sh
   python install_skill.py --project-root <your-project>
   ```
2. Install Python runtime dependencies (`requirements.txt`) into a Python 3.10+ environment
   as shown above.
3. Optional external tools for full `ready_for_review` delivery:
   - **ERD rendering:** Install `diagram-design` (plus Playwright + Chromium:
     `python -m pip install playwright && python -m playwright install chromium`) if available,
     or rely on an available local renderer (e.g., Graphviz, Mermaid CLI, or HTML/SVG export).
     Without a renderer, delivery stays `draft` with an explicit limitation.
   - **DOCX page rendering:** Microsoft Word or LibreOffice (`soffice`) is needed to render
     every page for visual inspection before `ready_for_review`.
4. Open a fresh Agent session in `<your-project>` and provide runtime file paths in natural
   language (never ask the Agent to invent a template):
   - **Create Mode example:** *"Use `database-design` to design the database from `local/input.xlsx`
     and generate `out/TKCSDL.docx` using our template `local/template.docx` (target DBMS: PostgreSQL 16)."*
   - **Update Mode example:** *"Use `database-design` to update `local/TKCSDL_v1.docx` with
     `local/input_v2.xlsx` (partial update for module X), using `local/template.docx`, and save
     the updated document to `out/TKCSDL_v2.docx`."*

## CLI and work directories

Use the resolved Python interpreter and skill root, keeping runtime artifacts in
a work directory outside Git. CLI artifacts are confined by `--workspace-root`;
when omitted the IR/output directory is the CLI default, not unrestricted access.

```
<python> <skill-root>/scripts/parse_input.py --input <input.xlsx> --output <raw.json>
<python> <skill-root>/scripts/qa_check.py --ir <ir.json> --stage design --json
<python> <skill-root>/scripts/ir_utils.py fingerprints --ir <ir.json> --output <hashes.json>
<python> <skill-root>/scripts/ir_utils.py plan-erd --ir <ir.json> --workspace-root <work_dir>
<python> <skill-root>/scripts/ir_utils.py revision --mode create --operation-date <YYYY-MM-DD>
<python> <skill-root>/scripts/diff_ir.py --previous <old-ir.json> --current <new-ir.json> --scope partial --output <diff.json>
<python> <skill-root>/scripts/build_docx.py inspect --template <template.docx> --output <inspection.json>
```

Quote every path containing spaces. See [doc-structure.md](references/doc-structure.md)
for mapping, confirmation, build/verify and rendered-page evidence contracts.
See [update-mode.md](references/update-mode.md) for baseline reconstruction,
rename specifications and scope safeguards. Helpers never execute migrations.

## Verification and limits

```
<python> -m pytest -q
<python> -m ruff check .
```

Install requirements-dev.txt for tests. Synthetic fixtures cover Create/Update,
OOXML, input preservation, ERD freshness/path/size checks and installer safeguards.
The OS/Python matrix in `.github/workflows/tests.yml` is configured for Windows,
Linux and macOS, Python 3.10–3.13; a configured matrix is not evidence that it ran.
Native Codex/Claude/Gemini/Antigravity end-to-end sessions on all those environments
have not been verified in this remediation. While deterministic extraction (`parse_input.py`)
and template inspection (`build_docx.py inspect`) have been checked against sample internal
structures, full end-to-end acceptance on actual corporate workbooks/templates remains
part of pilot testing.

Structural QA does not prove 3NF or optimal performance. Excel formulas are not
calculated: important missing caches require opening/saving in Excel. Chartsheets
are skipped with a warning. Word pagination/TOC requires a renderer/application;
python-docx alone cannot recalculate it. Tracked changes, comments and OLE objects
remain unsupported for automated update and force draft. Arbitrary nested Word
layouts are outside the single-standard-template pilot; targeted unsupported
structures must fail explicitly rather than silently lose data.


Manifest validation follows the [Agent Skills specification](https://agentskills.io/specification),
including top-level compatibility. The bundled skill-creator quick_validate used
here still rejects that valid field due to its older allowlist; tests/test_skill_manifest.py
checks the current manifest contract without modifying the global validator.
