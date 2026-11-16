# Databricks Dialect — Non-Functional Constraints

- **Pure.** No I/O. Verified without a workspace: exact SQL text,
  `sqlglot` parsing (`read="databricks"`), and `build_catalog` over
  recorded rows.
- **Target:** Unity Catalog on Databricks Runtime 13.3 LTS or later.
