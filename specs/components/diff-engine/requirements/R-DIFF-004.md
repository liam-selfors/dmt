# R-DIFF-004

**R-DIFF-004** — For matched columns, the type MUST be compared as `normalize_physical(render_type(desired.type))` against `normalize_physical(catalog column meta.physical_type)`. When they differ, `type-system`'s `classify_change(catalog logical type, desired logical type)` decides: `identical` produces no change; `widening` an `alter_column_type` classified `safe`; `narrowing` or `incompatible` (including an unparsable catalog type) one classified `destructive`. `detail.from_type`/`to_type` are the two normalized physical texts.
