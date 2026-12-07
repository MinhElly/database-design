# Rules — Performance, Indexing, Partitioning & Naming (`RPERF-*`, `RNAME-*`)

Confirm the target DBMS (`postgresql`, `mysql`, `sqlserver`, `oracle`) before finalizing physical types and DDL syntax.

## 1. Data Types (`RPERF-01` .. `RPERF-03`)

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RPERF-01` | **Oversized Key Columns** | Avoid `TEXT` or oversized `VARCHAR(>128)` for PK/FK/indexed columns. Prefer `BIGINT`, `UUID`, or bounded `VARCHAR`. |
| `RPERF-02` | **FK / PK Type Mismatch** | Every FK column must match the exact data type and length/precision of its referenced PK column. |
| `RPERF-03` | **Unbounded String / Precision** | Flag generic `VARCHAR` without length or monetary columns using `FLOAT`/`DOUBLE` instead of `DECIMAL(p, s)` / `NUMERIC(p, s)`. |

## 2. Indexing (`RPERF-04` .. `RPERF-07`)

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RPERF-04` | **Missing FK Index** | Every FK column (or leading column of a composite index) should be indexed to prevent lock escalation and slow joins. |
| `RPERF-05` | **Filter / Sort Columns** | Frequently filtered/sorted columns (status, date range, tenant/org ID) should have supporting single or composite indexes. |
| `RPERF-06` | **Composite Index Column Order** | Order composite index columns from highest selectivity / equality predicates first, then range/sort columns. |
| `RPERF-07` | **Redundant / Duplicate Indexes** | Flag duplicate index column lists or left-prefix duplicates (e.g., `(a)` when `(a, b)` already exists with the same uniqueness/type). |

## 3. Partitioning & Retention (`RPERF-08`)

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RPERF-08` | **High-Volume Table Partitioning** | Tables flagged as high-volume (audit logs, transaction history, events, CDRs) should propose a `partition` strategy: `range` by day/month on `created_at`/`tx_date`, or `hash` on tenant/entity ID, along with a `retention` policy (e.g., archive/drop after N months). |

## 4. Naming & Standard Columns (`RNAME-01` .. `RNAME-03`)

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RNAME-01` | **snake_case Convention** | Schemas, tables, columns, and indexes should use lowercase `snake_case` (`^[a-z][a-z0-9_]*$`). |
| `RNAME-02` | **Consistent Prefixes / Suffixes** | Index names: `idx_<table>_<cols>` or `uq_<table>_<cols>`; FK constraints: `fk_<table>_<ref>`; PK: `pk_<table>`. |
| `RNAME-03` | **Standard Audit & Soft-Delete Columns** | Operational tables should consistently include audit columns (`created_at`, `created_by`, `updated_at`, `updated_by`) and soft-delete (`is_deleted` / `deleted_at`) if project policy requires it. |
