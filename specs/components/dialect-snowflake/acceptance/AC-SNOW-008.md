# AC-SNOW-008

Covers: R-SNOW-007
Kind: generated-test

```gherkin
Given a node with every column type of the mapping, a primary key, a unique key, a foreign key, an identity column, defaults, a description, a grant and all physical options
When every DDL renderer is called (create_schema, create_table, drop_table, rename_table, add_column, drop_column, rename_column, alter_column_type, alter_column_nullable, add_constraint, drop_constraint, comment_table, comment_column, grant, revoke, rebuild_table)
Then each returned statement parses with sqlglot read="snowflake" without raising
```
