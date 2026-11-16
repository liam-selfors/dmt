# PostgreSQL Dialect — Non-Functional Constraints

- **Pure.** No I/O at run time; the live database is used only by tests.
- **Third-party imports:** none at run time. Tests MAY use `psycopg`
  against `VAR-DMT-TEST-POSTGRES-DSN` and MUST be skipped when it is
  unset; each live test creates and drops its own schema named
  `dmt_test_<random hex>`.
- **Supported servers:** PostgreSQL 13 and later.
