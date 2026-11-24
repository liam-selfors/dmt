# AC-DCORE-013

Covers: R-DCORE-008
Kind: generated-test

`d = BaseDialect()`; `con` is an in-memory `duckdb` connection that has run: `CREATE SCHEMA core`; `CREATE SCHEMA other`; `CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, email VARCHAR UNIQUE)`; `CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, customer_id INTEGER REFERENCES core.customers (id), amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))`; `CREATE TABLE other.junk (x INTEGER)`. A query's rows are dicts keyed by `cur.description` names. DuckDB names constraints itself, so no constraint names are asserted.

```gherkin
Given con and d
When every query of d.introspection_queries(["CORE"]) is run and its rows, keyed by query name, go to d.build_catalog
Then each query's column names are exactly those `CatalogRows.md` lists, in order
And the nodes are exactly table.core.customers and table.core.orders, descriptions ""
And orders' columns are id, customer_id, amount: types integer, integer, decimal(10,2); nullable false, true, false; defaults None, None, "0"; descriptions ""
And customers has primary key ["id"] and one unique key ["email"]
And orders has primary key ["id"] and one foreign key ["customer_id"] → table.core.customers ["id"], on_delete and on_update no_action
And an orders check expression contains "amount >= 0", and no node has indexes
```

```gherkin
Given d
When d.introspection_queries(["core"], "wh") is called
Then it has the six query names of `CatalogRows.md` and every information_schema is preceded by "wh."
```
