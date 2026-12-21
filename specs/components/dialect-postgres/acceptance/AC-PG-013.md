# AC-PG-013

Covers: R-PG-007
Kind: generated-test

```gherkin
Given dialect() and introspection_queries(["core"])
When each of the six queries is parsed with sqlglot.parse_one(sql, read="postgres")
Then each has an ORDER BY at its top level, with 2 sort expressions for tables, 3 for columns and checks, and 4 for key_constraints, foreign_keys and indexes
  and the first two sort expressions of every query are the schema name and the table name it selects
```
