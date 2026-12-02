# Constraint Fixtures — Non-Functional Constraints

- **Leaves no data behind.** Every fixture's statements run between one
  `connection.begin()` and a `connection.rollback()` that runs whatever
  happens, including when a statement or a test raises; nothing is ever
  committed.
- **Isolation.** One fixture's failure or error never stops the others.
- **Third-party imports:** `yaml` (PyYAML, `safe_load` only).
