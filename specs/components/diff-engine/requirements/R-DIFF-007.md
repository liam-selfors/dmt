# R-DIFF-007

**R-DIFF-007** — Checks MUST be matched by name when `capabilities.constraint_names` is true, and otherwise by expression after lower-casing, removing all whitespace and one level of enclosing parentheses. When matched by name and `previous` holds a check of that name on the same entity with a different expression, the check MUST produce `drop_constraint` followed by `add_constraint`.
