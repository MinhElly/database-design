# One complete overall ERD

See [output-contract.md](output-contract.md) for presentation. ERD layout is unrelated
to physical table partitioning.

## Renderer policy

Prefer installed diagram-design. This workflow explicitly overrides generic
subsystem budgets (5 tables, 8 columns, 6 edges), truncation, default skin and
confirm-before-drawing/default-color onboarding. The user already authorizes
rendering with template colors. Use column-level table/port conventions and add
cardinality/optionality alongside known ON DELETE/ON UPDATE. Never edit installed
skills' global SKILL.md, type references, style-guide or validation scripts.

The SVG canvas/viewBox may grow for the full model; Word page geometry stays
unchanged. A small editorial page preset is not mandatory for the internal SVG.
No stubs, overflow rows or hidden fields. The complete fitted Word image may
require zoom; disclose that in chat.

Run applicable self_check.py --offline and verify_geometry.py. Correct actual
geometry defects. Record failures due to generic budgets/unsupported primitives
and switch to a suitable local renderer rather than looping. After two failed
repair passes, reassess renderer/layout explicitly. The owner authorizes automatic
selection of an available local fallback; no extra renderer-selection approval.
It must preserve every field/type/key and column relation, palette, cardinality
and known referential actions, with inspectable source and PNG. Record renderer,
version and fallback reason internally. Use offline fonts and no schema uploads.
If no renderer meets the contract, keep draft and report the blocker.

## Scope, fingerprint and export

Exactly one diagram: level 1, diagram_type db-schema, all canonical table keys in
tables, stub_tables empty. Legacy plans may be inspected but not reused for delivery.
Inspect template visual_style including theme colors before drawing. Record
brand_profile.template_content_sha256, palette/font roles and layout_config with
renderer version/export parameters. Multiple FKs sharing columns remain distinct;
composite mappings preserve column order. Never infer FKs solely from names.

Before rasterization calculate width × height. Keep PNGs within 64 million pixels,
lowering scale without omitting content or disabling Pillow protection. Retain a
readable internal vector/source for zoom inspection. Invalid/oversize PNG is a QA
error, not an uncaught crash.

Single-line commands work in PowerShell and POSIX shells:

```
<python> "<skill-root>/scripts/ir_utils.py" fingerprints --ir <ir.json> --output <fingerprints.json>
<python> "<skill-root>/scripts/ir_utils.py" plan-erd --ir <ir.json> --previous <previous-ir.json> --workspace-root <work_dir> --output <plan.json>
<python> "<skill-root>/scripts/qa_check.py" --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work_dir> --json
```

Only record the fingerprint associated with the actual render. Changed IR, palette,
layout or renderer requires regeneration/reinspection, not a new hash on an old PNG.
CLI recomputes current fingerprints and checks missing/stale hashes, confined paths
and PNG integrity. Record renderer_version on the diagram so checks are reproducible.

Three distinct checks: structural scope, artifact integrity/freshness, and actual
semantic/visual inspection of all fields/types/keys and relationship endpoints,
roles, cardinality/actions. Inspect full-resolution image and same-size DOCX
placement before marking semantic review complete. A valid PNG or geometry pass
never proves semantic correctness.
