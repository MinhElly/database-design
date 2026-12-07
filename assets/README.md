# Assets Directory

Static schemas and example configurations used by the `database-design` Skill:

- [ir.schema.json](./ir.schema.json) — Unified Intermediate Representation (IR) JSON Schema (independent schema version `1.1.0`).
- [brand-profile.example.json](./brand-profile.example.json) — Example styling profile for external `diagram-design` ERD rendering. Copy to a local `assets/brand-profile.json` (gitignored) to customize company colors and offline system fonts.

## Internal DOCX Templates (Runtime-Supplied Only)

- **Do NOT commit real internal `.docx` templates to this repository.** `.docx` files are excluded via `.gitignore` to protect corporate templates and customer documents.
- Supply your organization's actual internal DOCX template path at runtime during document generation.
- Do not assume every internal template uses fixed filenames, predefined `{{placeholder}}` tags, or specific Word bookmarks. The Skill inspects the actual runtime template structure, maps IR fields to it, and populates a new copy while preserving corporate styles and formatting.
- See [references/doc-structure.md](../references/doc-structure.md) for the complete runtime template inspection and mapping workflow.
