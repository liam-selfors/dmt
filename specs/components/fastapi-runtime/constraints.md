# FastAPI Runtime — Non-Functional Constraints

- **The component itself imports the standard library only.** The module
  whose text it returns imports the standard library, FastAPI, Starlette
  and SQLAlchemy 2.0 or later (Core), never a database driver by name at
  import, and nothing of dmt: an app runs without dmt installed.
- **The text is an ordinary module of this component's directory**, read
  as a file, so that linters and readers see Python, not a string.
- **SQL safety.** Every value is a bound parameter; the one statement
  SQLAlchemy has no expression for, `LOCK TABLE`, quotes its identifiers
  with the dialect's preparer.
- **Synchronous.** Requests run in FastAPI's thread pool; everything in
  the module is safe to call from many threads at once.
- **Tests** write the text to a package in a temporary directory and
  import it. In the criteria, "the runtime" is that imported module
  (`Runtime`, `install` and the rest of `interface/data/Runtime.md`);
  this component's own module has only `runtime_source`. A DuckDB test
  database is a file named `db.duckdb`, so no schema shares its name. PostgreSQL tests use `VAR-DMT-TEST-POSTGRES-DSN`, are skipped
  when it is unset, and create and drop their own schema named
  `dmt_test_<random hex>`.
