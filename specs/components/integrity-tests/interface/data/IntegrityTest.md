# `IntegrityTest`, `TestResult`, `TestRun`

Dataclasses, fields in this order:

```json
{"name": "foreign_key__orders__fk_orders_customer", "unique_id": "entity.shop.orders",
 "kind": "foreign_key", "constraint": "fk_orders_customer", "mode": "test",
 "sql": "SELECT ..."}
```

A `not_null` test has `constraint` = the column name and `mode` `native`.

`TestResult`: the test's fields followed by `status` (`pass`, `fail`,
`error`), `failures` (int, `0` on error), `sample` (list of row dicts),
`message` (str, `""` on pass). `TestRun`: `results` (list of
`TestResult`), `summary` (`{"pass": n, "fail": n, "error": n}`),
`status` (`pass` when every result passes, else `fail`).
