# R-SCH-007

**R-SCH-007** — `json_schema()` MUST allow a column `default` (of an entity, template or source table) to be a string, an integer, a number, a boolean, or a mapping with exactly the required key `sql` whose value is a string, and `validate` MUST accept each of those. Any other value gives exactly one issue, `must be a string, a number, a boolean or a mapping`, at the default; inside a mapping, an extra key gives `unknown key <key>`, a missing `sql` gives `missing required key sql`, and an `sql` that is not a string gives `must be a string`, each at that place (D16).
