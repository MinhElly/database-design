# Rules — Context-Aware Performance, Indexing, Partitioning & Naming (`RPERF-*`, `RNAME-*`)

This reference guides **Step 2 (Design)** for physical database design recommendations.

**Core Principle:** Physical design decisions depend on target DBMS/version, query patterns, data volume, growth, write overhead, and retention. Do **not** equate general best practices with mandatory requirements unless backed by project standards. Mark DBMS- or workload-dependent choices as `status: "pending_confirmation"` when required context is missing.

**Responsibility split:**
- **AI Agent:** Evaluates DBMS capabilities, workload patterns, index selectivity, composite ordering, partitioning rationale, and project naming standards.
- **Python (`scripts/qa_check.py`):** Deterministically checks index/partition column existence and determinable FK/PK type compatibility.

---

## 1. Context Prerequisites

Before finalizing physical design, inspect `ir.target_dbms`, `ir.target_dbms_version`, `ir.workload_context`, and `table.workload`:

- **Target DBMS & Version:** If `target_dbms` is `null` or `"unknown"`, continue logical design, avoid DBMS-specific DDL assumptions (do not silently assume PostgreSQL), and mark physical recommendations pending.
- **Workload & Volume:** Consider access pattern (OLTP vs OLAP vs mixed), read/write ratio, key filter/join/sort queries, estimated row count, growth rate, and retention/archival policy.
- **Internal Standards:** Respect `workload_context.naming_convention` and project-specific standards over generic defaults.

---

## 2. Data Types (`RPERF-01` .. `RPERF-03`)

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-01` | **Key Column Sizing** | Avoid unbounded `TEXT` or excessively wide strings for PK/FK/frequently indexed columns unless required by a confirmed external identifier. Consider `BIGINT`, `UUID` (native or binary per DBMS), or bounded `VARCHAR`. |
| `RPERF-02` | **FK / Referenced Key Type Compatibility** | Every FK column must match a compatible data type and precision/length with its referenced PK/UNIQUE column (verified structurally by `scripts/qa_check.py` when determinable). |
| `RPERF-03` | **Precision & Domain Sizing** | Flag generic unbounded strings where bounded domains apply and floating-point types (`FLOAT`/`DOUBLE`) used for exact monetary/financial quantities where fixed-point `DECIMAL(p, s)` / `NUMERIC(p, s)` is required. |

---

## 3. Indexing (`RPERF-04` .. `RPERF-07`)

Every recommended index in `table.indexes` must include a concise `reason` citing the query, join, uniqueness, or lock-avoidance rationale.

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-04` | **Foreign Key Indexing (Context-Aware)** | Evaluate FK columns for join performance and parent delete/update locking, **taking DBMS behavior and existing indexes into account**. Do **not** blindly add a standalone index for every FK: check whether the FK is already the leading column of an existing composite index or PK, whether the DBMS auto-indexes FKs (e.g., MySQL InnoDB), and whether the table is write-heavy or tiny. |
| `RPERF-05` | **Filter, Join & Sort Support** | Recommend single or composite indexes only when supported by concrete query patterns (equality filters, joins, range scans, `ORDER BY`). Avoid creating separate indexes on every low-selectivity filter column (e.g., boolean flags) without partial/filtered index or composite justification. |
| `RPERF-06` | **Composite Index Column Order** | Order composite columns based on actual access predicates (typically equality predicates first, then range/sort columns), accounting for covering/index-only scan needs and DBMS-specific index types (B-tree, GIN, hash, clustered, filtered/partial). |
| `RPERF-07` | **Redundant / Overlapping Indexes** | Flag duplicate index definitions and left-prefix redundancies (e.g., `(a)` when non-unique `(a, b)` with the same index type already serves `(a)` lookups), balancing read gains against write/storage overhead. |

---

## 4. Physical Table Partitioning & Retention (`RPERF-08`)

> **Distinction:** Physical table partitioning (storage-level range/hash/list splits) is completely separate from **ERD splitting** (visual diagram grouping in [rules-erd-partition.md](./rules-erd-partition.md)).

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-08` | **Justified Partitioning & Retention** | Do **not** recommend partitioning solely because a table is large or flagged `is_high_volume`. Propose `table.partition` only when justified by a combination of: (1) high volume/growth, (2) dominant partition-pruning query predicates (e.g., date/time range or tenant key), (3) lifecycle/retention operations (dropping/archiving old partitions), and (4) target DBMS support (including PK/unique constraint alignment with partition keys). Always document `reason` and `retention`, or mark `status: "pending_confirmation"` if volume/query/retention data is missing. |

---

## 5. Naming & Standard Columns (`RNAME-01` .. `RNAME-03`)

Apply these as **project-configurable guidelines**, deferring to documented internal standards whenever provided:

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RNAME-01` | **Identifier Naming Style** | Check consistency with the project's declared naming convention (commonly lowercase `snake_case`, `^[a-z][a-z0-9_]*$`, unless the organization specifies another convention such as Oracle uppercase or legacy prefixes). |
| `RNAME-02` | **Constraint & Index Naming** | Encourage consistent, predictable prefixes/suffixes (e.g., `pk_<table>`, `fk_<table>_<ref>`, `uq_<table>_<cols>`, `idx_<table>_<cols>`) aligned with the organization's naming standard and DBMS identifier length limits. |
| `RNAME-03` | **Audit & Soft-Delete Columns** | Check whether operational tables consistently apply the project's declared audit (`created_at`, `created_by`, `updated_at`, `updated_by`) or soft-delete policy. Treat as advisory unless mandated by project standards. |
