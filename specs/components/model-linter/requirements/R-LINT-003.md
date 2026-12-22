# R-LINT-003

**R-LINT-003** — `lint` MUST raise `LintConfigError` naming the problem for: an unknown rule id; a severity other than `off`, `warn`, `error` or the boolean `false`, which is `off` (YAML reads an unquoted `off` as `false`); an unknown option for a rule; an option value of the wrong type (`columns` not bool, `case` not one of its values, `patterns` not a list of strings, `max` not a positive int); or a `config` with any top-level key other than `rules`.
