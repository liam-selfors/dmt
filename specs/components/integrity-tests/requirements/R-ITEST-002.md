# R-ITEST-002

**R-ITEST-002** — Test names MUST be `<kind>__<entity name>__<constraint name>` (`not_null__<entity name>__<column>` for not-null tests), and `sql` MUST be `dialect.integrity_query(node, kind, constraint)` (the `Column` for not-null). Tests MUST be ordered by unique id, then name.
