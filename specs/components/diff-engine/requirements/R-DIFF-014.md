# R-DIFF-014

**R-DIFF-014** — A desired check or foreign key whose mode is `native`, matched (R-DIFF-006, R-DIFF-007) to a catalog constraint that the change set keeps (no `drop_constraint` for it), whose catalog name is in the catalog node's `meta.unvalidated_constraints` (compared case-insensitively), MUST produce `validate_constraint` with `constraint` and `constraint_kind` the desired constraint's, `detail.name` the catalog name, and message `validate <kind> <catalog name> on <relation key>`. A catalog node without that key has every constraint validated.
