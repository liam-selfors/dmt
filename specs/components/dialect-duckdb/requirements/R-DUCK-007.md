# R-DUCK-007

**R-DUCK-007** — `normalize_default(raw)` MUST strip outer parentheses and casts (`CAST(x AS T)` → `x`, `x::T` → `x`) and lower-case `current_timestamp`, `now()` (→ `current_timestamp`) and `current_date`, so each default dmt accepts introspects back to the text dmt rendered.
