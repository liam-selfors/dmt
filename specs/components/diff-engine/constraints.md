# Diff Engine — Non-Functional Constraints

- **Pure.** No I/O. The dialect object is used only for its hooks
  (`render_type`, `normalize_physical`, `render_default`,
  `normalize_default`), `capabilities` and `name`.
- **Third-party imports:** `sqlglot` (check expression equivalence,
  R-DIFF-007).
- **Deterministic.** Changes are sorted as R-DIFF-012 states.
- **Scale.** 2000 entities of 30 columns diff in under 5 seconds.
- **Fake dialects in tests** subclass `dialect-core`'s `BaseDialect` and override only what a criterion names, because `diff` calls the whole dialect protocol (for example `accepted_value_checks`, R-DIFF-007).
