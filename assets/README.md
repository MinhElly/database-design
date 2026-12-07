# Assets Directory

Static templates, JSON schemas, and brand configuration used by the `database-design` skill:

- `TKCSDL_template.docx` — Place your corporate Word template here (required for `scripts/build_docx.py`).
- [ir.schema.json](./ir.schema.json) — Unified Intermediate Representation (IR) JSON Schema.
- [brand-profile.example.json](./brand-profile.example.json) — Copy to `assets/brand-profile.json` and customize company colors and offline system fonts for `diagram-design`.

## Required Word Template Elements

1. **Hidden Bookmarks** (repeating blocks):
   - `TPL_ERD_BLOCK`
   - `TPL_TABLE_BLOCK`
   - `TPL_CODE_BLOCK`
2. **Document Placeholders**:
   See [references/doc-structure.md](../references/doc-structure.md) for the complete list of `{{placeholder}}` tags.
