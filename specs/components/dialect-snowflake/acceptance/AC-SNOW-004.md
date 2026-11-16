# AC-SNOW-004

Covers: R-SNOW-003
Kind: generated-test

```gherkin
Given dialect() and node core.orders with column status string(10), a grant {"privilege": "select", "to": ["analyst"]}
When grant, revoke and alter_column_default (status default removed) are called, and alter_column_default with status default "'x'"
Then they return ["GRANT SELECT ON TABLE core.orders TO ROLE analyst"], ["REVOKE SELECT ON TABLE core.orders FROM ROLE analyst"], ["ALTER TABLE core.orders ALTER COLUMN status DROP DEFAULT"], and the last raises UnsupportedOperation
```
