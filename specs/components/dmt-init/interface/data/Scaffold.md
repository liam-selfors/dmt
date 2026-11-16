# Scaffold files

- `dmt_project.yml`: `name: <name>`, `version: "0.1.0"`,
  `config-version: 1`, `profile: <name>`, `model-paths: ["models"]`.
- `models/example.yml`: version 1 with entity `customer` (`id` bigint
  primary key, `email` string(320) not null unique, `created_at`
  timestamp_tz default `current_timestamp`, description) and `orders`
  (`id` bigint primary key, `customer_id` bigint not null references
  `ref('customer')`, `amount` decimal(12,2) with check `amount >= 0`,
  description), schema unset.
- `profiles.yml`: for `duckdb`, profile `<name>` with target `dev`
  (`type: duckdb`, `path: <name>.duckdb`, `schema: main`); for another
  adapter, the same shape with `type: <adapter>`, `schema: <name>` and
  every key of that adapter in `connectors`' `ConnectionKeys.md` as a
  commented line, secrets as `{{ env_var('DMT_<KEY>') }}`.
- `.gitignore`: `target/`, `dmt_packages/`, `*.duckdb`, `*.duckdb.wal`.
- `README.md`: the project name and the commands `dmt debug`, `dmt
  compile`, `dmt plan`, `dmt apply`, `dmt test`, `dmt docs generate`.
