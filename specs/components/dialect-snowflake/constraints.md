# Snowflake Dialect — Non-Functional Constraints

- **Pure.** No I/O. Verified without a Snowflake account: exact SQL text,
  `sqlglot` parsing (`read="snowflake"`), and `build_catalog` over
  recorded result rows.
- **Identifier case.** Snowflake upper-cases unquoted identifiers; names
  the catalog returns in upper case are matched to the model
  case-insensitively by callers (`relation_key` lower-cases).
