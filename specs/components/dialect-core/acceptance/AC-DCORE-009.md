# AC-DCORE-009

Covers: R-DCORE-009
Kind: generated-test

```gherkin
Given BaseDialect() bound to a manifest holding node core.customer (id bigint) and node core.orders with primary key [id, line], foreign key [customer_id] -> core.customer [id], and check expression "amount >= 0"
When integrity_query is called for primary_key, foreign_key, check, and not_null on column amount
Then each returned query parses with sqlglot, the primary key query contains "GROUP BY id, line" and "HAVING COUNT(*) > 1" and "IS NULL",
  the foreign key query contains "NOT EXISTS" and "core.customer", the check query is "SELECT * FROM core.orders WHERE NOT (amount >= 0)", and the not_null query is "SELECT * FROM core.orders WHERE amount IS NULL"
```
