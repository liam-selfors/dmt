# R-COMP-016

**R-COMP-016** — A column `default` MUST be one of: an integer or decimal literal, a single-quoted string literal (with `''` escapes), `true`, `false`, `null`, `current_timestamp` or `current_date` (case-insensitive), else `E215`. `identity: true` on a column whose type is not `smallint`, `integer` or `bigint` MUST be `E213`.
