# Assets Directory

Static schemas and example configurations used by the `database-design` Skill:

- [ir.schema.json](./ir.schema.json) — Unified Intermediate Representation (IR) JSON Schema (independent schema version `1.1.0`).
- [brand-profile.example.json](./brand-profile.example.json) — Profile shape for ERD rendering. Derive actual colors/fonts from the supplied Word template (`inspect.visual_style`); the example colors are not the default for deliverables. Record the source template hash and use offline fonts where needed.

## Internal DOCX Templates (Runtime-Supplied Only)

- **Do NOT commit real internal `.docx` templates to this repository.** `.docx` files are excluded via `.gitignore` to protect corporate templates and customer documents.
- Supply your organization's actual internal DOCX template path at runtime during document generation.
- Do not assume every internal template uses fixed filenames, predefined `{{placeholder}}` tags, or specific Word bookmarks. The Skill inspects the actual runtime template structure, maps IR fields to it, and populates a new copy while preserving corporate styles and formatting.
- Any change to a template asset, structure or page size requires explicit user approval of concrete proposed changes before modification. Do not enlarge the ERD page or add foldout sections merely to improve readability.
- See [references/doc-structure.md](../references/doc-structure.md) for the complete runtime template inspection and mapping workflow.
