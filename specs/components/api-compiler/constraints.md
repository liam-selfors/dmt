# API Compiler — Non-Functional Constraints

- **Third-party imports:** none.
- **Pure and deterministic.** No file or environment access; issues are
  returned in the order of their pointers in the section, top to bottom.
- **Collect, don't stop.** Every independent issue is reported, not only
  the first.
- **Never imports a handler or guard.** The model has to compile where the
  project's own code is not installed.
