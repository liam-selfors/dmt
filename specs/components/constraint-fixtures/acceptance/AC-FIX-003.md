# AC-FIX-003

Covers: R-FIX-004
Kind: generated-test

Database: an in-memory DuckDB (`duckdb.connect()`) on which the test runs `CREATE SCHEMA core`, `CREATE TABLE core.customer (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, CHECK (length(email) > 3))` and `CREATE TABLE core.orders (id INTEGER PRIMARY KEY, customer_id INTEGER, amount DECIMAL(12,2))`, then inserts and commits the order `(50, 77, 1)`, whose customer does not exist. `C` is an object over that DuckDB connection with `adapter_type` "duckdb", `execute(sql, params=None)` and `query(sql, params=None)` (rows as dicts keyed by lower-cased column name) running on the raw connection, `begin()` calling its `begin()` and `rollback()` its `rollback()`, recording every SQL text it executes.

Manifest `M` (`manifest-types`, project_name "shop"): entity `customer` (unique id `entity.shop.customer`, schema `core`, columns `id` integer not null and `email` string not null, primary key `pk_customer` [id], check `ck_customer_email` "length(email) > 3") and entity `orders` (`entity.shop.orders`, schema `core`, columns `id` integer not null, `customer_id` integer and `amount` decimal(12,2), primary key `pk_orders` [id], foreign key `fk_orders_customer` [customer_id] to `entity.shop.customer` [id], check `ck_orders_amount` "amount >= 0"). Modes: `{"entity.shop.customer": {"pk_customer": "native", "ck_customer_email": "native"}, "entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test", "ck_orders_amount": "test"}}`. The dialect is `dialect-core`'s `BaseDialect`.

Fixtures (built as `Fixture` values, path "fixtures/f.yml"): `one_customer` customer [{id: 1, email: "a@b.c"}] expect accepted; `orphan_order` setup [one_customer], orders [{id: 1, customer_id: 99, amount: 5}] expect caught, constraint fk_orders_customer; `negative_amount` setup [one_customer], orders [{id: 2, customer_id: 1, amount: -1}] expect rejected; `short_email` customer [{id: 2, email: "x"}] expect rejected; `good_order` setup [one_customer], orders [{id: 3, customer_id: 1, amount: 10}] expect accepted; `bad_setup` setup [short_email], orders [{id: 4, customer_id: 2, amount: 1}] expect caught; `email_twice` setup [one_customer, orphan_order], customer [{id: 1, email: "d@e.f"}] expect caught.

```gherkin
Given that database, M, the modes and the fixtures in that order
When run_fixtures(fixtures, M, modes, C, BaseDialect()) is called
Then it returns seven results named, in order, one_customer, orphan_order, negative_amount, short_email, good_order, bad_setup, email_twice
And afterwards core.customer has 0 rows and core.orders has exactly the row (50, 77, 1)
And the one_customer row is inserted exactly once while running email_twice, before the orphan_order row

Given the same database and fixtures
When run_fixtures is called with select ["entity.shop.customer"]
Then the results are one_customer, short_email and email_twice, in that order
```
