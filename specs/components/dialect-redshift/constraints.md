# Redshift Dialect — Non-Functional Constraints

- **Pure.** No I/O. Verified without a cluster: exact SQL text, `sqlglot`
  parsing (`read="redshift"`), and `build_catalog` over recorded rows.
