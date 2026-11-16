# AC-BQ-004

Covers: R-BQ-003
Kind: generated-test

```gherkin
Given dialect() and node core.orders with columns a string and b bigint not null, and grants select to ["group:analysts@x.com"] and all to ["user:etl@x.com"]
When add_column(b), add_column(a), alter_column_nullable for a made non-nullable, drop_constraint(primary_key), comment_column(a with description "x"), and grant are called
Then add_column(b) and the nullability change raise UnsupportedOperation, add_column(a) is ["ALTER TABLE core.orders ADD COLUMN a STRING"], drop_constraint is ["ALTER TABLE core.orders DROP PRIMARY KEY"], comment_column is ["ALTER TABLE core.orders ALTER COLUMN a SET OPTIONS (description='x')"],
  and grant returns the GRANT `roles/bigquery.dataViewer` statement to "group:analysts@x.com" and the GRANT `roles/bigquery.dataEditor` statement to "user:etl@x.com"
```
