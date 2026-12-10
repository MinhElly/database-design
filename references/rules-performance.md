# Rules — Context-Aware Performance, Indexing, Partitioning & Naming (`RPERF-*`, `RNAME-*`)

This reference guides **Step 2 (Design)** for physical database design recommendations alongside the mandatory [Checklist Thiết Kế CSDL](checklist-standards.md).

**Core Principle:** BA input is not expected to specify physical tuning. Types/bounds, nullable and UI filter flags come from input; corrections need confirmation (`input_adjustment_approval`). The designer analyzes keys, constraints, indexes, soft-delete `status`, audit columns, encryption flags, and whether partitioning is warranted. Use supplied facts and Checklist standards (`standards_profile: "checklist"`, `logical_fk_only: true`) rather than emitting `chưa cấp` for technical choices. Do not present estimated volumes, retention or business rules as source facts. Reserve `pending_confirmation` for a material ambiguity that the available context cannot resolve.

**Responsibility split:**
- **AI Agent:** Evaluates DBMS capabilities, workload patterns, index selectivity, composite ordering, partitioning rationale, and project naming standards.
- **Python (`scripts/qa_check.py`):** Deterministically checks index/partition column existence and determinable FK/PK type compatibility.

---

## 1. Context Prerequisites

Before finalizing physical design, inspect `ir.target_dbms`, `ir.target_dbms_version`, `ir.workload_context`, and `table.workload`:

- **Target DBMS & Version:** No default is selected. Retain null/unknown and ask when DBMS-specific physical design must be settled. Do not invent a target to pass QA.
- **Workload & Volume:** Consider access pattern (OLTP vs OLAP vs mixed), read/write ratio, key filter/join/sort queries, estimated row count, growth rate, and retention/archival policy.
- **Internal Standards:** Respect `workload_context.naming_convention` and project-specific standards over generic defaults.

---

## 2. Data Types (`RPERF-01` .. `RPERF-03`)

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-01` | **Key Column Sizing** | Avoid unbounded `TEXT` or excessively wide strings for PK/FK/frequently indexed columns unless required by a confirmed external identifier. Consider `BIGINT`, `UUID` (native or binary per DBMS), or bounded `VARCHAR`. |
| `RPERF-02` | **FK / Referenced Key Type Compatibility** | Every FK column must match a compatible data type and precision/length with its referenced PK/UNIQUE column (verified structurally by `scripts/qa_check.py` when determinable). |
| `RPERF-03` | **Precision & Domain Sizing** | Flag generic unbounded strings where bounded domains apply and floating-point types (`FLOAT`/`DOUBLE`) used for exact monetary/financial quantities where fixed-point `DECIMAL(p, s)` / `NUMERIC(p, s)` is required. |

### Resolving technical omissions

- **Strict Sheet Fidelity for Field Lengths:** Preserve supplied data types and bounds **verbatim** from the Sheet. **Never infer, guess, or propose missing field lengths, precision, or scale** for unbounded Sheet types (e.g., `VARCHAR`, `DECIMAL` stay bare as `VARCHAR`, `DECIMAL`, with `length: null` / `precision: null` / `scale: null`). Future updates may supply bounds directly on the Sheet. Any change or addition to input type/bounds requires explicit user confirmation (`input_adjustment_approval`), never silent application.
- Native UUID, integers, BOOLEAN, DATE/TIMESTAMP and TEXT do not require a fabricated SQL length. The Word and ERD projections use the same exact type.
- **Triggers:** Do not analyze, infer, or propose database triggers; the Trigger slot in TKCSDL is always `N/A`.
- Design PKs from stable identifiers/candidate keys and FKs from ownership and explicit/semantic relationships; names alone are insufficient. Align FK types with target keys. Avoid redundant UNIQUE/index entries already covered by the PK.
- Infer index candidates from the BA's searches, filters, lists, joins and ordering. `Filterable=x` is a useful access clue, not an instruction to index every field. State assumed query patterns, consider composite prefixes and write cost, and include only justified candidates.
- Evaluate partitioning rather than demanding a BA partition specification. Prefer no partition when scale, pruning and lifecycle evidence do not justify it; record partition null and partition_rationale in IR/QA. Propose partitioning only with clearly labelled workload/retention assumptions and DBMS constraint compatibility. Never invent measured row counts or retention commitments.
- Keep physical `nullable` separate from `input_required`. If PK implementation requires changing nullable, ask for an adjustment first; the Word Nullable column still shows N only for explicit BA required/NOT NULL evidence.

---

## 3. Indexing (`RPERF-04` .. `RPERF-07`)

Every recommended index in `table.indexes` must include a concise `reason` citing the query, join, uniqueness, or lock-avoidance rationale.

If no justified index is proposed or supplied, keep `indexes` empty and leave the DOCX index table data cells blank (including numbering). Retain the table and headers; do not add `N/A`, `chưa cấp`, or an explanation row. In TKCSDL output, only Part 2 is developed; do not create physical-design deliverables in excluded Parts 3–7.

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-04` | **Foreign Key Indexing (No Physical FK Constraint)** | Per Checklist #20, do **not** create physical `FOREIGN KEY` constraints in the DB (`logical_only: true` on logical relationship entries); **only index every FK column** (`[ref_table]_id`) with a single-column index `idx_<column_name>` to support joins and lookups. |
| `RPERF-05` | **Single-Column Filter & Join Indexes** | Recommend single-column indexes (`idx_<column_name>`) only on FK reference columns and high-selectivity filter/join/sort columns. **Do not use composite indexes**, and **do not create indexes on low-cardinality columns** (`BOOLEAN`, `ENUM`, `TINYINT`, `status`, or flag/type columns with few distinct values). |
| `RPERF-06` | **No Composite Indexes** | Keep every index single-column (`len(columns) == 1`) named `idx_<column_name>` per Checklist #12. Evaluate whether existing filter queries are covered by individual single-column indexes without adding multi-column composites. |
| `RPERF-07` | **Redundant / Duplicate Indexes** | Flag duplicate index definitions on the same column or redundant indexes already covered by the PK (`id`) or a single-column `UNIQUE` constraint. |

---

## 4. Physical Table Partitioning & Retention (`RPERF-08`)

> **Distinction:** Physical table partitioning is a storage decision, independent of ERD layout. TKCSDL delivery uses one complete overall ERD as specified in [rules-erd-partition.md](./rules-erd-partition.md).

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-08` | **Justified Partitioning & Retention** | Tables with strong time-based growth (access logs, data change logs, `*_history`, `*_log`) MUST use **year or month range partitioning** (e.g. `RANGE` on `created_date`) per Checklist #17. For low-volume master/config tables where pruning benefits are not established, set `partition: null` with rationale. Explicitly label estimated volume/retention assumptions and verify DBMS constraint compatibility. |

---

## 5. Naming, Mandatory Columns & Security (`RNAME-01` .. `RNAME-05`)

Apply the full rules in [checklist-standards.md](./checklist-standards.md) (`RCHK-*`) unless explicitly overridden by confirmed legacy project standards:

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RNAME-01` | **Identifier Naming Style & Length** | English lowercase `snake_case` (`^[a-z][a-z0-9_]*$`), **≤ 30 characters**, no SQL keywords (`ORDER`, `GROUP`, `SELECT`, `FROM`, `WHERE`, `JOIN`, `INDEX`, `KEY`, `TABLE`, `DATABASE`, `USER`, `ROLE`, `GRANT`, `EXPLAIN`, `DESCRIBE`), no vague words (`data`, `info`, `temp`), no obscure abbreviations, singular table names (`user_account`), alphabetical junction tables (`[table1]_[table2]`), no table-name prefix on own non-FK columns (`name` not `document_name`). |
| `RNAME-02` | **Constraint, Key & Index Naming** | PK column `id` (`UUID`), PK constraint `pk_<table>_<col>` (e.g. `pk_user_id`), logical FK `fk_<table>_<col>` (`[ref_table]_id`), single-column index `idx_<col>`. |
| `RNAME-03` | **Boolean, Date/Time, Status & Amount Naming** | Booleans use adjectives/participles/nouns without `is_`/`can_`/`has_` (`runnable`, `subscribed`, `union_member`). Dates use `[desc]_date` (`DATE`), datetimes use `[desc]_at` (`DATETIME`, except audit `created_date`/`last_modified_date`). Status uses `status` or `[entity]_status`. Money/quantities use `[desc]_amount` (`DECIMAL(19,4)` for currency/salary; `SMALLINT` for year). |
| `RNAME-04` | **Mandatory `status` (Soft Delete) & Audit Columns** | Every table MUST have `status` (`ACTIVE`, `DELETED`, ...; soft-delete sets `status = 'DELETED'` instead of `is_deleted`/`deleted` or physical delete) and all 4 audit columns: `created_date DATETIME`, `last_modified_date DATETIME`, `created_by VARCHAR(50)`, `last_modified_by VARCHAR(50)`. |
| `RNAME-05` | **Sensitive Data Encryption** | Sensitive fields (passwords, tokens, national ID/CCCD/CMND, passport, personal secrets) must be flagged `encrypted: true` with `encryption_note` and never stored plaintext. |
