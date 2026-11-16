# Model Compiler — Non-Functional Constraints

- **Third-party imports:** `sqlglot` (parsing check expressions only).
- **Deterministic.** The same documents, project and target always give
  an equal Manifest and the same diagnostics in the same order (sorted by
  path, then line, then code).
- **Collect, don't stop.** One compile reports every independent error
  it can find, not only the first.
- **Scale.** 2000 entities with 30 columns and 3 foreign keys each
  compile in under 15 seconds.
