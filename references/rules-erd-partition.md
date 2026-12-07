# Rules — ERD Partitioning & `diagram-design` Integration

Large schemas cannot fit into a single diagram due to `diagram-design`'s density budget (`layout-budget`). Partition ERDs into two levels.

## 1. Two-Level ERD Hierarchy

1. **Level 1 — System Overview ERD (`diagram_type: er`)**
   - Each node represents a **module / subsystem**.
   - Edges represent cross-module foreign key relationships (with cardinality / FK counts).
2. **Level 2 — Module Detail ERDs (`diagram_type: db-schema`)**
   - Target density: **8–15 tables per diagram** (hard split if a module exceeds 15 tables).
   - Displays physical tables, columns, data types, PKs, and FKs.
   - **Cross-module stub tables**: When table `A` in module `M1` references table `B` in module `M2`, render `B` as a **stub node** (table name + PK column only, visually muted) inside `M1`'s diagram so FK lines stay readable without duplicating full columns.

## 2. Module Clustering Algorithm (`partition_erd.py`)

1. **Primary source**: Use the `module` (phân hệ) column from the `Input CSDL` sheet whenever populated.
2. **Fallback clustering** (when `module` is missing):
   - Step 1: Group tables by connected/dense communities in the FK graph (e.g., greedy modularity / label propagation).
   - Step 2: Refine/group isolated tables using common table-name prefixes (e.g., `auth_*`, `inv_*`, `ord_*`).
   - Step 3: Mark inferred modules as `source: "auto_clustered"` and prompt the user to confirm before finalizing.
3. **Oversized module split**: If any module has >15 tables, split into sub-diagrams (`<module>_part1`, `<module>_part2`, ...) maximizing internal FK cohesion.

## 3. `diagram-design` Workflow & Stability Controls

- Install once: `npx skills add cathrynlavery/diagram-design`
- **Brand Onboarding**: Configure company colors and offline system fonts in a profile (see `assets/brand-profile.example.json`) instead of the default orange theme.
- **Content-Hash Caching**: Compute a deterministic SHA-256 `content_hash` for each diagram's spec (tables, columns, PK/FKs, brand profile). If the hash matches the cached artifact, **skip re-rendering** to prevent nondeterministic layout drift.
- **Quality Gates**:
  1. Generate HTML/SVG via `diagram-design`.
  2. Run `self_check.py` (must pass with zero clipping or text-overlap errors).
  3. Export PNG at 2x–3x scale via `export_png.py` (or SVG via `export_svg.py`) for sharp DOCX insertion.
  4. If a diagram still fails width/density checks, automatically split it further into smaller sub-diagrams.
- **Cross-referencing**: Assign every diagram a stable ID (e.g., `ERD-00` overview, `ERD-01`..`ERD-N` modules), caption, and link to the corresponding Section 2.x table descriptions.
