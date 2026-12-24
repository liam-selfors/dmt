# R-DCORE-015

**R-DCORE-015** — `BaseDialect` MUST have the methods `fold_identifier(name)`, which returns how the platform stores an unquoted identifier `name` (the base returns `name` unchanged; dialects that fold override it), and `quoted()`, which returns a shallow copy of the dialect, keeping its class, bound manifest and every other attribute, whose `quoting` is `True`, leaving the original's `quoting` unchanged (liam-selfors/dmt#81).
