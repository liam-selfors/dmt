# Export Task — Testing

"The project" is a temporary directory with `dmt_project.yml` (`name:
shop`, `config-version: 1`), `profiles.yml` (profile `shop`, target
`dev`, output `dev: {type: duckdb, path: dev.duckdb, schema: main}`) and
`models/shop.yml` with `version: 1`, the entity `product` (`product_id`
bigint primary key, `slug` string(80) not null unique) and an `api`
with a public resource of it at `/products` with the operation `list`.
Every call passes `--project-dir` and `--profiles-dir` with it.
