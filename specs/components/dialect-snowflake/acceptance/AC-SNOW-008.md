# AC-SNOW-008

Covers: R-SNOW-007
Kind: generated-test

```gherkin
Given a node with every column type of the mapping, a primary key, a unique key, a foreign key, a check (mode native), an identity column, defaults, a description, a grant and every physical option except pipe_loaded
When every DDL renderer is called (create_schema, create_table, drop_table, rename_table, add_column, drop_column, rename_column, alter_column_type, alter_column_nullable, add_constraint (for each constraint, the check with mode native), drop_constraint, comment_table, comment_column, grant, revoke, rebuild_table)
Then each returned statement parses with sqlglot read="snowflake" without raising
```
