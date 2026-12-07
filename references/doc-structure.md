# Document Structure — `TKCSDL_template.docx` Mapping

`build_docx.py` fills `assets/TKCSDL_template.docx` in place, preserving all corporate styles, headers, footers, and logos.

## 1. Document-Level Placeholders

- **Cover Page**: `{{system_name}}`, `{{system_short_name}}`, `{{customer_name}}`, `{{project_code}}`, `{{doc_code}}`, `{{year}}`
- **Revision History Table**: `{{change_date}}`, `{{change_location}}`, `{{change_type}}`, `{{change_source}}`, `{{old_version}}`, `{{change_desc}}`, `{{new_version}}`
- **Sign-off Page**: `{{prepared_date}}`, `{{prepared_title}}`, `{{reviewer_1_date}}`, `{{reviewer_1_title}}`, `{{reviewer_2_date}}`, `{{reviewer_2_title}}`, `{{approver_date}}`, `{{approver_title}}`
- **Section 2 Overview**: `{{erd_link}}`, and in the Table Catalog: `{{table_name}}`, `{{table_desc}}`

## 2. Repeating Blocks (Hidden Bookmarks)

Three hidden Word bookmarks mark prototype blocks cloned once per item:

| Bookmark | Repeated Per | Placeholders Inside Block |
| :--- | :--- | :--- |
| `TPL_ERD_BLOCK` | Module / Overview ERD | `{{module_name}}`, `{{erd_image}}` |
| `TPL_TABLE_BLOCK` | Physical Table | `{{table_name}}`, `{{table_desc}}`, `{{field_name}}`, `{{data_type}}`, `{{nullable}}`, `{{unique}}`, `{{key}}`, `{{default}}`, `{{field_desc}}`, `{{pk_columns}}`, `{{fk_columns}}`, `{{index_name}}`, `{{index_columns}}`, `{{trigger_desc}}` |
| `TPL_CODE_BLOCK` | Section 5.x Auto-Code Rule | `{{code_name}}`, `{{column_name}}`, `{{code_rule}}` |

## 3. Headings, TOC, and Indexes

- Use native Word `Heading 1`, `Heading 2`, `Heading 3` styles so Table of Contents, List of Figures, and List of Tables update automatically.
- Keep Section 2.x table heading `17pt` override as configured in the template unless the user opts to standardize it to `Heading 2` size.
- **A–Z Lookup Index**: Generated table listing every table and column alphabetically with its section number / page reference.
- **Appendices**:
  - Appendix A: Reference DDL (target DBMS)
  - Appendix B: 3NF Validation Findings & Approved Exceptions
  - Appendix C: Mockup Screen ↔ DB Column Traceability Matrix

## 4. Template Notes

- Index table in `TPL_TABLE_BLOCK` currently has 3 columns (`STT`, `Tên index`, `Cột tham chiếu`). Add an `Index Type / Notes` column or a `Partition` subsection only after template sign-off.
- Set Word `dirty="true"` on TOC/LOF/LOT fields (and update via LibreOffice/Word automation when available) so fields refresh automatically on open.
