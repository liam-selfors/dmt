# FastAPI Runtime — Testing

"The test database" is a fresh schema with these tables, made with plain
DDL, on each of a DuckDB file and, where a criterion says "each
database" or names PostgreSQL, a PostgreSQL schema:

- `app_user`: `user_id` bigint primary key, `handle` varchar(40), with
  the rows 1 `ada` and 2 `bo`.
- `product`: `product_id` bigint primary key, `slug` varchar(80) unique
  not null, `stock` integer not null with the check `stock >= 0`, with
  the rows 1 `atlas` 1 and 2 `blue` 5.
- `orders`: `user_id` bigint, `product_id` bigint with a foreign key
  named `fk_orders_product` to `product`, primary key both columns, empty.

"The runtime" is a `Runtime` on it with SQLAlchemy `Table`s for these
three by those names, `user=("app_user", "user_id")` and `references`
`{(<schema>, "orders", "fk_orders_product"): "unknown_product"}`.
A `returns` is `pydantic.TypeAdapter(dict)` unless a criterion says
otherwise. An answer is written as its status and its `error`. Tests
dispose the engine before they drop a schema.
