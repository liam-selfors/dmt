# AC-DCORE-017

Covers: R-DCORE-005
Kind: generated-test

`d` is `BaseDialect()`. Node `o` is `orders` in schema `core` with column `id integer` nullable false. Node `nw` is `orders` in schema `core` with columns `id integer` nullable false and `status string(10)` nullable true with accepted_values `["new", "done"]`, and no other constraint. Results are Python lists; `\n` is a newline.

```gherkin
Given d, o and nw
When rebuild_table(o, nw, {"ck_orders_status_values": "native"}) is called
Then its first statement is exactly "CREATE TABLE core.orders__dmt_new (\n  id INTEGER NOT NULL,\n  status VARCHAR(10),\n  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n)"
When rebuild_table(o, nw, {"ck_orders_status_values": "test"}) is called
Then no statement contains "CHECK"
When normalize_default is called with "nextval('s'::regclass)", "f(1, '1,1'::text)", "'x'::character varying(10)", "( 0 )", "(1 + 2) * (3 + 4)" and "(CURRENT_DATE)"
Then it returns "nextval('s'::regclass)", "f(1, '1,1'::text)", "'x'", "0", "(1 + 2) * (3 + 4)" and "current_date"
When logical_type is called with "DOUBLE PRECISION" and "TIMESTAMP WITH TIME ZONE"
Then it returns "float64" and "timestamp_tz"
When nw's unique_keys, foreign_keys, checks, indexes and grants are set to None and create_table(nw, {}) is called
Then it returns exactly the one statement "CREATE TABLE core.orders (\n  id INTEGER NOT NULL,\n  status VARCHAR(10)\n)"
```
