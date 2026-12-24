# AC-PLAN-035

Covers: R-PLAN-018
Kind: generated-test

```gherkin
Given a Pg subclass of `dialect-core` BaseDialect named "postgres" whose fold_identifier lower-cases, with quoting off, and a catalog with table shop."Customer" (columns id bigint and "Email" string, primary key on id)
And a manifest with entity Customer in schema shop (columns id bigint primary key, Email string, and a new column Phone string) and a new entity Order_Line in schema shop (id bigint primary key)
When plan is called
Then the plan adds column phone to shop."Customer" with SQL containing "\"shop\".\"Customer\"" and "\"phone\"", creates table "shop"."order_line", has no step on column Email, and the caller's manifest still names its entity Customer with column Email and Phone
And with the same manifest and a catalog whose table is shop.customer (column email), the plan's SQL contains no double quote
```
