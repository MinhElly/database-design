# Rules — 3NF Normalization & Semantic Analysis (`R3NF-*`)

This reference guides **Step 2 (Design)** when analyzing relational structure, candidate keys, functional dependencies, and normalization trade-offs.

**Responsibility split:**
- **AI Agent:** Performs semantic normalization analysis (candidate keys, functional dependencies, business meaning, and denormalization evaluation).
- **Python (`scripts/qa_check.py`):** Performs deterministic structural checks only (schema validity, PK presence/consistency, FK target key validity, type compatibility). Structural QA never proves 3NF.

---

## 1. Formal Normalization vs Project Conventions

Keep these two categories distinct when evaluating a schema:

- **Formal Normalization (1NF / 2NF / 3NF):** Depends strictly on **atomic attribute domains**, **all candidate keys**, and **confirmed functional dependencies (`X -> Y`)**—not just the declared primary key or column naming style.
- **Project Conventions:** Practices such as surrogate `id` keys, `snake_case` naming, audit columns, or mandatory declared PK constraints are design standards and structural integrity rules, not formal proofs of normal form.

> **Important:** Do **not** claim a table violates 3NF solely because it lacks a declared primary key. A missing declared PK is a structural/relational integrity issue (`R3NF-01` / `QA-PK`) that must be resolved before confirming candidate keys and normalization.

---

## 2. Rule Catalog (`R3NF-*`)

Naming patterns and repeated prefixes below are **heuristic signals** to trigger domain and functional-dependency investigation—never automatic proof of a violation.

| Rule ID | Scope | Description | Heuristic Signal (Requires Semantic Verification) |
| :--- | :--- | :--- | :--- |
| `R3NF-01` | Structural / 1NF Prerequisite | **Missing Declared Primary Key**: Every physical table should declare an explicit PK before finalizing design. | No `constraints.primary_key` and no column with `is_pk = true`. Report as structural/key issue, not as proof of 3NF failure. |
| `R3NF-02` | 1NF | **Potential Repeating Column Groups**: Numbered sibling columns may represent a 1-to-many child entity. | Column names like `phone_1`, `phone_2`, `item_1`, `item_2`. Verify whether slots are fixed domain attributes (e.g., `address_line_1`, `address_line_2`) vs unbounded repeating entities. |
| `R3NF-03` | 1NF | **Potential Multi-Valued Column**: Single column storing lists, delimited IDs, or embedded arrays of entities. | Descriptions/types mentioning CSV, comma-separated IDs, or `*_ids` / `*_list`. Distinguish true multi-valued relational links from justified opaque payloads (e.g., JSON metadata). |
| `R3NF-04` | 2NF | **Partial Dependency on a Composite Candidate Key**: A non-prime attribute depends on a proper subset of any candidate key (not only the chosen PK). | Table has composite PK or composite unique key `(k1, k2)` and a non-key attribute functionally depends on `k1` or `k2` alone. Verify via confirmed FDs. |
| `R3NF-05` | 3NF | **Transitive Dependency**: A non-prime attribute depends on another non-prime attribute (`K -> A -> B`, where `A` is not a superkey and `B` is non-prime). | Groups of non-key columns sharing an entity prefix (e.g., `customer_name`, `customer_tax_code`) alongside a business/foreign key. Verify whether values are live references (violation) or point-in-time historical snapshots (valid business semantics). |
| `R3NF-06` | 3NF / Redundancy | **Derived, Calculated, or Cached Column**: Stored value derived from other attributes or aggregates. | Names/descriptions like `total_*`, `sum_*`, `count_*`, `amount_after_*`. Do **not** automatically classify as a violation—evaluate whether it is an immutable financial snapshot, audit requirement, or justified performance cache. |

---

## 3. Functional Dependency Analysis Workflow

1. **Identify all candidate keys** for each table (declared PK plus natural/business unique keys), not only surrogate IDs.
2. **Record functional dependencies** in `table.functional_dependencies` (`determinant -> dependent`), tagging each as `status: "confirmed"` (backed by business specs) or `status: "inferred"` (requires stakeholder confirmation).
3. **Evaluate 1NF → 2NF → 3NF** against the recorded candidate keys and FDs.
4. **Never claim proof of 3NF** if key functional dependencies remain unconfirmed—state explicitly that the assessment is provisional pending business confirmation.

---

## 4. Preserving Business Semantics & Denormalization Exceptions

- **Design actively, distinguish assumptions:** In Create Mode, choose a normalized schema, candidate keys and FDs from business semantics and record technical choices as proposed/inferred with rationale; BA need not supply a finished schema. Propose decompositions and constraints within the requested design scope without representing them as source facts. Ask when competing business meanings would change the model. In Update Mode, preserve the confirmation requirement for every update, with explicit approval of destructive effects. Structural checks alone never prove 3NF; explain the assumed FD basis for the assessment.
- **Legitimate non-violations & approved exceptions:**
  - **Historical snapshots** (e.g., `unit_price`, `tax_rate`, or `customer_address` captured on an invoice/order at transaction time) carry distinct temporal semantics and are **not** 3NF violations.
  - **Intentional denormalization** (e.g., pre-aggregated balances, reporting rollups, high-read projections) should be documented using `denormalization_exception: { approved, reason, approved_by, status }` on the table or column.
  - Include approved exceptions and pending normalization findings in the specification review and (where the internal template supports it) the TKCSDL document.
