# R-TSQL-007

**R-TSQL-007** — `normalize_default` MUST strip the outer parentheses SQL Server adds (`((0))` → `0`, `(N'x')` → `'x'`, `(getdate())` → `current_timestamp`).
