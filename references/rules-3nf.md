# Rules — 3NF Normalization (`R3NF-*`)

Every normalization check emits a structured finding with a stable `rule_id` in `ir.json`.

## Rule Catalog

| Rule ID | Normal Form | Description | Heuristic / Detection |
| :--- | :--- | :--- | :--- |
| `R3NF-01` | 1NF | **Missing Primary Key**: Every table must define a Primary Key (`is_pk = true`). | `len(pk_columns) == 0` |
| `R3NF-02` | 1NF | **Repeating Column Groups**: Columns with numeric suffixes indicate repeating groups. | Column names matching `.*_(1|2|3|4|5)$` within the same table (e.g., `phone_1`, `phone_2`). |
| `R3NF-03` | 1NF | **Multi-valued Column**: Single column storing delimited lists or arrays of entities. | Descriptions/types mentioning CSV, comma-separated IDs, or multi-value lists (`*_ids`, `*_list`). |
| `R3NF-04` | 2NF | **Partial Dependency on Composite PK**: Non-key column depends on only part of a composite primary key. | Table has composite PK `(k1, k2)` and non-key column naming/prefix strongly correlates with `k1` or `k2` alone. |
| `R3NF-05` | 3NF | **Transitive Dependency**: Non-key column depends on another non-key column rather than the PK. | Groups of non-key columns sharing an entity prefix (e.g., `customer_name`, `customer_tax_code`, `addr_street`, `addr_ward`, `addr_city`) alongside a foreign/business key. |
| `R3NF-06` | 3NF | **Derived / Calculated Column**: Stored value can be computed from other columns or aggregates. | Names/descriptions matching `total_*`, `sum_*`, `count_*`, `avg_*`, `amount_after_*` without an explicit denormalization exception. |

## Policy: Suggest, Never Auto-Mutate Silently

1. Automated 3NF detection relies on structural and naming heuristics; true functional dependencies require domain knowledge.
2. `validate_3nf.py` records **suggestions** (`auto_suggested: true`, `needs_confirmation: true`) rather than destructively rewriting user tables without confirmation.
3. **Intentional Denormalization**:
   - Users may mark a table or column with `denormalization_exception: { approved: true, reason: "..." }` (e.g., snapshot price on `order_items`, reporting summary columns).
   - Approved exceptions are suppressed from error/warning lists and documented in the **3NF Exceptions** appendix of the DOCX.
