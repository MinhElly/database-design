# TKCSDL — Automated Database Design Skill

AI Skill and Python pipeline for generating and updating **Tài liệu Thiết kế Cơ sở Dữ liệu (TKCSDL)** `.docx` deliverables from an `Input CSDL` spreadsheet, UI mockups, and optional previous `.docx` versions.

## Architecture Overview

Every input source (spreadsheet, mockup, previous `.docx`) is normalized into a single JSON **Intermediate Representation (IR)** defined in [assets/ir.schema.json](./assets/ir.schema.json). Both **Mode A (New Design)** and **Mode B (Update)** share the same validation, ERD partitioning, diagram rendering, and DOCX generation pipeline.

```text
database-design/
├── SKILL.md                   # Skill manifest & workflow (agentskills.io/specification)
├── README.md
├── pyproject.toml             # Python project & pytest configuration
├── requirements.txt           # Python runtime & dev dependencies
├── assets/
│   ├── README.md              # Template & brand setup instructions
│   ├── ir.schema.json         # Unified Intermediate Representation (IR) JSON Schema
│   └── brand-profile.example.json
├── references/
│   ├── rules-3nf.md           # 1NF/2NF/3NF rules (R3NF-*) & exception handling
│   ├── rules-performance.md   # Data types, indexing, partitioning, naming rules
│   ├── rules-erd-partition.md # Level 1/2 ERD partitioning & diagram-design integration
│   ├── input-schema.md        # "Input CSDL" sheet columns & mockup mapping
│   ├── doc-structure.md       # DOCX template placeholders, bookmarks & sections
│   └── update-mode.md         # Mode B diff/merge, note preservation & warnings
├── scripts/
│   ├── ir_utils.py            # Shared IR I/O, validation, and hashing helpers
│   ├── parse_input.py         # Input CSDL sheet -> IR JSON
│   ├── parse_mockup.py        # Mockup -> screen fields & IR reconciliation
│   ├── parse_prev_doc.py      # Previous DOCX -> IR JSON
│   ├── validate_3nf.py        # 3NF rule checker
│   ├── validate_perf.py       # Performance, index, partition & naming checker
│   ├── partition_erd.py       # Module clustering & ERD spec generator
│   ├── diff_ir.py             # Old IR vs New IR -> changelog & breaking changes
│   ├── render_diagrams.py     # diagram-design runner + PNG/SVG cache
│   ├── build_docx.py          # IR + diagrams + template -> TKCSDL.docx
│   └── qa_check.py            # Automated end-to-end QA assertions
└── tests/
    ├── fixtures/
    │   └── sample_ir.json     # Minimal valid IR fixture
    └── test_ir_schema.py      # Smoke tests for IR schema and scripts
```

## Prerequisites

1. **Python 3.10+**
   ```bash
   python -m venv .venv
   pip install -r requirements.txt
   ```
2. **diagram-design skill** (for HTML/SVG/PNG ERD generation):
   ```bash
   npx skills add cathrynlavery/diagram-design
   ```
   Playwright is used by `diagram-design` (`export_png.py` / `export_svg.py`).

## Template Setup

Place your company template at `assets/TKCSDL_template.docx`. See [assets/README.md](./assets/README.md) and [references/doc-structure.md](./references/doc-structure.md) for required `{{placeholder}}` tags and hidden bookmarks (`TPL_ERD_BLOCK`, `TPL_TABLE_BLOCK`, `TPL_CODE_BLOCK`).

## Implementation Roadmap

1. **Phase 1 — Foundation**: Finalize `Input CSDL` columns & IR schema, implement `parse_input.py` and basic `build_docx.py`.
2. **Phase 2 — Rule Engine**: Implement `validate_3nf.py` and `validate_perf.py` with rule IDs.
3. **Phase 3 — ERD Integration**: Implement `partition_erd.py` and `render_diagrams.py` with `diagram-design` + brand onboarding.
4. **Phase 4 — Update Mode**: Implement `parse_prev_doc.py`, `diff_ir.py`, and handwritten note preservation.
5. **Phase 5 — Mockup & Polish**: Implement `parse_mockup.py`, screen-column trace appendix, A–Z index, and formatting polish.
6. **Phase 6 — QA & Release**: Validate on 2–3 real projects, add golden test fixtures, release v1.

## Running Tests

```bash
pytest
```
