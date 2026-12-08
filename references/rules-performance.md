# Rules — Context-Aware Performance, Indexing, Partitioning & Naming (`RPERF-*`, `RNAME-*`)

This reference guides **Step 2 (Design)** for physical database design recommendations.

**Core Principle:** BA input is not expected to specify physical tuning. Types/bounds, nullable and UI filter flags come from input; corrections need confirmation. The designer analyzes keys, constraints, indexes and whether partitioning is warranted. Use supplied facts and reasonable, explicit assumptions about access paths; document rationale and `status: "proposed"` rather than emitting `chưa cấp`. Do not present estimated volumes, retention or business rules as source facts. Reserve `pending_confirmation` for a material ambiguity that the available context cannot resolve.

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

- For each attribute, consider domain, valid values, Unicode, expected maximum and lifecycle. Preserve supplied bounds; for unbounded BA types (`VARCHAR`, `DECIMAL`), propose missing bounds/precision/scale with `status: "proposed"` and rationale (QA warning `QA-INPUT-BOUND-PROPOSED`, disclosed in chat for Dev/SA review). Avoid one arbitrary length for every string. A correction to an explicitly supplied BA type or bound must be proposed and confirmed, not applied silently.
- Native UUID, integers, BOOLEAN, DATE/TIMESTAMP and TEXT do not require a fabricated SQL length. The Word and ERD projections use the same final type.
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
| `RPERF-04` | **Foreign Key Indexing (Context-Aware)** | Evaluate FK columns for join performance and parent delete/update locking, **taking DBMS behavior and existing indexes into account**. Do **not** blindly add a standalone index for every FK: check whether the FK is already the leading column of an existing composite index or PK, whether the DBMS auto-indexes FKs (e.g., MySQL InnoDB), and whether the table is write-heavy or tiny. |
| `RPERF-05` | **Filter, Join & Sort Support** | Recommend single or composite indexes only when supported by concrete query patterns (equality filters, joins, range scans, `ORDER BY`). Avoid creating separate indexes on every low-selectivity filter column (e.g., boolean flags) without partial/filtered index or composite justification. |
| `RPERF-06` | **Composite Index Column Order** | Order composite columns based on actual access predicates (typically equality predicates first, then range/sort columns), accounting for covering/index-only scan needs and DBMS-specific index types (B-tree, GIN, hash, clustered, filtered/partial). |
| `RPERF-07` | **Redundant / Overlapping Indexes** | Flag duplicate index definitions and left-prefix redundancies (e.g., `(a)` when non-unique `(a, b)` with the same index type already serves `(a)` lookups), balancing read gains against write/storage overhead. |

---

## 4. Physical Table Partitioning & Retention (`RPERF-08`)

> **Distinction:** Physical table partitioning is a storage decision, independent of ERD layout. TKCSDL delivery uses one complete overall ERD as specified in [rules-erd-partition.md](./rules-erd-partition.md).

| Rule ID | Check | Context-Aware Guidance |
| :--- | :--- | :--- |
| `RPERF-08` | **Justified Partitioning & Retention** | Evaluate volume/growth, pruning queries, lifecycle/retention and DBMS constraints. Choose no partition with rationale when benefits are not established. If proposing partitions under estimated workload, explicitly label assumptions and document `reason`, key/unique compatibility and any unresolved retention policy. Missing BA tuning input is not automatically a blocker; ask only when an actual lifecycle/business decision is needed. |

---

## 5. Naming & Standard Columns (`RNAME-01` .. `RNAME-03`)

Apply these as **project-configurable guidelines**, deferring to documented internal standards whenever provided:

| Rule ID | Check | Guidance |
| :--- | :--- | :--- |
| `RNAME-01` | **Identifier Naming Style** | Check consistency with the project's declared naming convention (commonly lowercase `snake_case`, `^[a-z][a-z0-9_]*$`, unless the organization specifies another convention such as Oracle uppercase or legacy prefixes). |
| `RNAME-02` | **Constraint & Index Naming** | Encourage consistent, predictable prefixes/suffixes (e.g., `pk_<table>`, `fk_<table>_<ref>`, `uq_<table>_<cols>`, `idx_<table>_<cols>`) aligned with the organization's naming standard and DBMS identifier length limits. |
| `RNAME-03` | **Audit & Soft-Delete Columns** | Check whether operational tables consistently apply the project's declared audit (`created_at`, `created_by`, `updated_at`, `updated_by`) or soft-delete policy. Treat as advisory unless mandated by project standards. |
