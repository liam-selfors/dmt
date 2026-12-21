# R-FRT-006

**R-FRT-006** — When an attempt fails, in `work` or at commit, with SQLSTATE `40001` or `40P01`, or on DuckDB with a transaction conflict, `run` MUST roll back and start again from the beginning of R-FRT-001 with a fresh Context, at most three attempts in all, and then answer 503 `busy`. SQLSTATE `55P03` (lock timeout) and SQLAlchemy's pool `TimeoutError` MUST be 503 `busy` without another attempt. An exception raised from a database error that `work` caught counts as that error only when it is the database error itself. `run` MUST log nothing for a `busy`.
