# R-DIFF-010

**R-DIFF-010** — Grants MUST be compared as sets of `(privilege, role)` against the same entity in `previous`: new pairs produce `grant`, removed pairs `revoke`. When `previous` lacks the entity (or is `None`), every desired grant produces `grant`. Grants are compared only when `capabilities.grants` is true. A `create_table` entity's grants still produce `grant` changes.
