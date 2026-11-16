# Diff Engine — Non-Functional Constraints

- **Pure.** No I/O. The dialect object is used only for its hooks
  (`render_type`, `normalize_physical`, `render_default`,
  `normalize_default`) and `capabilities`.
- **Deterministic.** Changes are sorted as R-DIFF-012 states.
- **Scale.** 2000 entities of 30 columns diff in under 5 seconds.
