# AC-FMOD-005

Covers: R-FMOD-005
Kind: generated-test

```gherkin
Given a manifest of project shop, adapter duckdb, with schema "Core", entities Customer (Id bigint identity primary key, Name string(20), joined date default current_date) and orders (id bigint primary key, customer_id bigint with a foreign key to Customer, order string(5)), and a source table
When tables_source's text for the dialect without quoting is imported
Then TABLES has the keys "Customer" and "orders"; Customer's table has the name "customer", schema "core", the columns' keys Id, Name and joined and names id, name and joined; the column keyed "order" has the name "order"
And with the DDL of the dialect's create_schema and create_table run on a DuckDB file, an insert of only Name through SQLAlchemy into a table made with an id default, a select that joins orders to Customer without an ON clause, and importing the module on an empty database that stays empty, all work
And with quoting True the names are "Customer", "Core" and "Id"
```
