# Deploy Executor — Non-Functional Constraints

- **Lock is always released** on every exit path once acquired (a
  `finally`), except when the process is killed; `break_lock` recovers.
- **Bound parameters.** Every value written to the audit tables is bound
  through `connectors`' `?` parameters, never interpolated.
- **Standard library only.**
