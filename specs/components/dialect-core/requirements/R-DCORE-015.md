# R-DCORE-015

**R-DCORE-015** — `BaseDialect` MUST have `fold_identifier(name)`, returning how the platform stores the unquoted identifier `name` (the base returns `name` unchanged; dialects that fold override it), and `with_stored_names(names)`, returning a shallow copy of the dialect (same class, bound manifest, `quoting` and every other attribute) whose `quote_identifier` also quotes, when quoting is off, every name that is exactly (case-sensitively) in `names`; every other name renders exactly as the original dialect renders it, and the original is unchanged (liam-selfors/dmt#81).
