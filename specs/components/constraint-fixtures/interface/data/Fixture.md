# `Fixture`, `FixtureResult`, `FixtureRun`

Dataclasses, fields in this order.

`Fixture`:

```json
{"name": "orphan_order", "path": "fixtures/billing.yml",
 "description": "", "setup": ["one_customer"],
 "inserts": [{"unique_id": "entity.shop.orders",
              "rows": [{"id": 1, "customer_id": 99, "amount": 5}]}],
 "expect": "caught", "constraint": "fk_orders_customer"}
```

`path` is relative to the project directory, `/`-separated.
`description` is `""` when absent, `setup` `[]`, `constraint` `null`.
`inserts` keeps the file's entity order and row order; each row's keys
are the manifest's spelling of the column names, in the file's order.

`FixtureResult`:

```json
{"name": "orphan_order", "path": "fixtures/billing.yml", "expect": "caught",
 "outcome": "caught", "caught_by": ["foreign_key__orders__fk_orders_customer"],
 "status": "pass", "message": "caught by foreign_key__orders__fk_orders_customer"}
```

`outcome` is `rejected`, `caught`, `accepted`, or `null` when the
fixture could not run (status `error`). `caught_by` lists integrity test
names in test order (`[]` unless the outcome is `caught`). `status` is
`pass`, `fail` or `error`.

`FixtureRun`: `results` (list of `FixtureResult`), `summary`
(`{"pass": n, "fail": n, "error": n}`), `status` (`pass` when every
result passes, else `fail`).
