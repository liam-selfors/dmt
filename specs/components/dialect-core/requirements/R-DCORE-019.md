# R-DCORE-019

**R-DCORE-019** — `BaseDialect` MUST have `stored_name(name)`, returning the name that SQL rendered with `quote_identifier(name)` refers to, as the platform stores it: `name` unchanged when `quote_identifier(name)` differs from `name` (the name is rendered quoted, whether because it needs quotes, quoting is on, or it is a stored name of `with_stored_names`), else `fold_identifier(name)`. Code that looks a modelled name up in names read from the database MUST compare `stored_name(name)` with them, and never accept a match on the name as written or on its folded form alone (D19).
