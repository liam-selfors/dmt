# AC-DUCK-011

Covers: R-DUCK-006
Kind: generated-test

```gherkin
Given in-memory DuckDB with the tables p and q, each with a bigint primary key id, and
  t (a_b integer, c integer, a integer, b_c integer, r bigint, unique (a_b, c), unique (a, b_c), foreign key (r) references p (id), foreign key (r) references q (id), check (a > 0), check (a < 9), check (a < c), check (a > 0 and c > 0)),
  for which DuckDB reports one name for both unique keys, one for both foreign keys, and two names for the four checks
When the introspection_queries for ["main"] run and build_catalog is called
Then table.main.t has unique keys on [a_b, c] and on [a, b_c], foreign keys to table.main.p and to table.main.q, each on [r] referencing [id], and four checks, one for each condition
```
