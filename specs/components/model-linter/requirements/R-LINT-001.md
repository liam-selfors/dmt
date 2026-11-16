# R-LINT-001

**R-LINT-001** — `lint` MUST apply every rule of `interface/data/LintRules.md` whose configured (or default) severity is not `off`, emitting one `LintFinding` per violation with the rule id, the severity, the node's unique id, the column name for column-level findings (else `None`), and a message naming the entity (and column).
