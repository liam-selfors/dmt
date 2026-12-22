# R-FRT-005

**R-FRT-005** — On DuckDB, a route with a `lock` MUST hold an in-process lock of this Runtime, one for each locked table, from before its transaction begins until after it has ended, waiting at most `lock_timeout` seconds and answering 503 `busy` when it can't get it; two requests that lock the same table are then never in a transaction at once. Other routes use a plain transaction, which is one snapshot.
