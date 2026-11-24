# AC-DCORE-012

Covers: R-DCORE-005
Kind: generated-test

`d` is `BaseDialect()`. Node `o` is `orders` in schema `core` with columns `id integer` nullable false and `legacy string(10)`. Node `nw` is `orders` in schema `core` with columns `id integer` nullable false and `amount decimal(10,2)` nullable false default `"0"`, and primary key `pk_orders` [`id`]; `nwi` is `nw` plus index `ix_amount` [`amount`]. Results are Python lists; `\n` is a newline.

```gherkin
Given d, o and nw
When each renderer below is called
Then it returns exactly:
  rebuild_table(o, nw, {"pk_orders": "native"}) → ["CREATE TABLE core.orders__dmt_new (\n  id INTEGER NOT NULL,\n  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n  CONSTRAINT pk_orders PRIMARY KEY (id)\n)", "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders", "DROP TABLE core.orders", "ALTER TABLE core.orders__dmt_new RENAME TO orders"]
  rebuild_table(o, nwi, {"pk_orders": "native"}) → the four statements above, then "CREATE INDEX ix_amount ON core.orders (amount)"
  create_table(nwi, {"pk_orders": "native"}, indexes=False) → only the CREATE TABLE statement of nwi
  add_constraint(o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational") → ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]
  create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": false}) → ["CREATE INDEX ix_o ON core.orders (id, legacy)"]; with ["id"] and unique true → ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]
  drop_index(o, "ix_o") → ["DROP INDEX core.ix_o"]
  grant(o, {"privilege": "select", "to": ["analyst", "bi"]}) → ["GRANT SELECT ON TABLE core.orders TO analyst", "GRANT SELECT ON TABLE core.orders TO bi"]
  grant(o, {"privilege": "all", "to": ["admin"]}) → ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"]
  revoke(o, {"privilege": "select", "to": ["bi"]}) → ["REVOKE SELECT ON TABLE core.orders FROM bi"]
```
