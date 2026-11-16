# AC-DUCK-010

Covers: R-DUCK-006
Kind: generated-test

```gherkin
Given an in-memory DuckDB with schemas s and other, a table s.p (id bigint primary key, code varchar unique, check id > 0, not null column n) and a table other.x
When introspection_queries(["S"]) run and their rows are inspected
Then tables lists only p, key_constraints lists a PRIMARY KEY on id and a UNIQUE on code with DuckDB-generated names, checks has one row whose check_clause is "id > 0", and no row anywhere comes from a NOT NULL constraint
```
