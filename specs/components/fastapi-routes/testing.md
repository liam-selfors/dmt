# FastAPI Routes — Testing

"The shop package" is generated from `Api` and `Manifest` values the
tests build directly, with adapter `duckdb` and `dialect-core`'s
`BaseDialect()`, for the tables `app_user` (`user_id` bigint primary
key, `handle` string(40)), `product` (`product_id` bigint primary key,
`slug` string(80) unique, `name` string(200), `kind` string(20),
nullable) and `price` (`product_id` bigint, foreign key to `product`,
`day` date, `amount` decimal(10,0); primary key both of `product_id` and
`day`), created on a DuckDB file with the dialect's DDL. The API's
`user` is `app_user` by `user_id`. The `current_user` dependency returns
the integer of the `X-User` header, or `None`. Handlers are functions of
a module the tests put on `sys.path`. Tests dispose `app.state.engine`.
