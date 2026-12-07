# Input Schema — Sheet `"Input CSDL"` & Mockups

## 1. Sheet `"Input CSDL"` (Primary Source)

Accepted formats: `.xlsx` (sheet named `Input CSDL` or configurable via `--sheet`) or `.csv`.

### Expected Columns

| Column (VN / Standard) | IR Field | Required | Notes |
| :--- | :--- | :--- | :--- |
| `STT` | — | No | Row sequence number |
| `Module` / `Phân hệ` | `table.module` | Recommended | Used directly for ERD partitioning |
| `Schema` | `table.schema` | No | Defaults to `public` if omitted |
| `Tên bảng` / `table_name` | `table.name` | **Yes** | Lowercase `snake_case` |
| `Mô tả bảng` / `table_desc` | `table.description` | Recommended | Business purpose of the table |
| `Tên cột` / `column_name` | `column.name` | **Yes** | Lowercase `snake_case` |
| `Kiểu dữ liệu` / `data_type` | `column.data_type` | **Yes** | e.g., `BIGINT`, `VARCHAR(100)`, `NUMERIC(18,2)` |
| `Nullable` / `Null` | `column.nullable` | No | `Y`/`N`, `TRUE`/`FALSE`, `NOT NULL` |
| `Unique` | `column.unique` | No | `Y`/`N` |
| `Key` (`PK`, `FK`, `PK,FK`) | `column.is_pk`, `column.is_fk` | Recommended | Defines primary & foreign keys |
| `Bảng tham chiếu` / `fk_ref` | `column.fk_ref` | Conditional | Required when `is_fk = true`, format `schema.table(column)` or `table.column` |
| `Mặc định` / `default` | `column.default` | No | Default SQL expression/value |
| `Mô tả cột` / `field_desc` | `column.description` | Recommended | Column business description |
| `Ghi chú` / `notes` | `column.manual_notes` | No | Constraints, enum values, exception tags |
| `Bảng lớn` / `high_volume` | `table.is_high_volume` | No | Triggers partition recommendation |

Header matching should normalize whitespace, case, and Vietnamese diacritics so minor header variations are handled gracefully (with warnings if required columns are missing).

## 2. Mockup Reconciliation (`parse_mockup.py`)

Mockup inputs (JSON screen specs, HTML exports, or annotated screen inventories) are secondary cross-check sources:

1. Extract `screen_id`, `screen_name`, `field_label`, `field_type`, `required`, and any hinted `db_mapping`.
2. Match mockup fields to `ir.tables[*].columns[*]` by explicit mapping or normalized name/description similarity.
3. Produce two discrepancy lists in `ir.mockup_trace`:
   - **Unmapped screen fields**: UI fields with no matching DB column.
   - **Unmapped DB columns**: DB columns (excluding standard technical/audit fields like `id`, `created_at`, `updated_at`) not seen on any screen.
4. **Safety Rule**: Any inferred column or mapping from mockups MUST carry `needs_confirmation: true` and must never be written into the final specification as confirmed truth without user review.
