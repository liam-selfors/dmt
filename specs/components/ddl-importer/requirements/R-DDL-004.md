# R-DDL-004

**R-DDL-004** — Any statement that fails to parse, or is not one of the supported kinds, MUST add a warning naming its 1-based statement number and kind (`unparsable` when parsing raises or when sqlglot's top-level result is a bare expression rather than a statement, e.g. `Not` for `THIS IS NOT SQL` or `Add` for `1 + 1`; statements such as `Create`, `Drop`, `Grant`, `Select` or `Command` are not unparsable) and be skipped.
