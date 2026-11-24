# AC-DCORE-013

Covers: R-DCORE-008
Kind: generated-test

The test uses an in-memory `duckdb` connection `con` (the `duckdb` Python package) and `d = BaseDialect()`. It runs, in order: `CREATE SCHEMA core`; `CREATE SCHEMA other`; `CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, email VARCHAR UNIQUE)`; `CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, customer_id INTEGER REFERENCES core.customers (id), amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))`; `CREATE TABLE other.junk (x INTEGER)`. To run a query it calls `cur = con.execute(sql)` and turns each row of `cur.fetchall()` into a dict keyed by the names in `cur.description`. DuckDB generates its own constraint names, so the scenario asserts no key, foreign key or check names.

```gherkin
Given con and d
When every query of d.introspection_queries(["CORE"]) is run and the rows, keyed by query name, are passed to d.build_catalog
Then each query's result column names are exactly the columns `interface/data/CatalogRows.md` lists for it, in that order
And the catalog has exactly the nodes table.core.customers and table.core.orders, each with description ""
And table.core.orders has columns id, customer_id, amount in that order, with types integer, integer, decimal(10,2), nullable false, true, false, defaults None, None, "0", and descriptions ""
And table.core.customers has primary key columns ["id"] and exactly one unique key, with columns ["email"]
And table.core.orders has primary key columns ["id"] and exactly one foreign key: columns ["customer_id"], ref_unique_id table.core.customers, referenced_columns ["id"], on_delete no_action, on_update no_action
And one check of table.core.orders has an expression containing "amount >= 0"
And neither node has indexes
```

```gherkin
Given d
When d.introspection_queries(["core"], "wh") is called
Then it has exactly the six query names of `interface/data/CatalogRows.md`
And every occurrence of information_schema in every query is immediately preceded by "wh."
```
