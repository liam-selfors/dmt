# AC-REG-002

Covers: R-REG-002
Kind: generated-test

```gherkin
Given nothing
When adapter_types() is called and get_dialect("mysql") is called
Then the first returns ["bigquery", "databricks", "duckdb", "fabric", "oracle", "postgres", "redshift", "snowflake", "sqlserver", "synapse"] and the second raises UnknownAdapterError mentioning "snowflake"
```
