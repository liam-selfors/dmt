# Scaffold files

- `dmt_project.yml`: `name: <name>`, `version: "0.1.0"`,
  `config-version: 1`, `profile: <name>`, `model-paths: ["models"]`.
- `models/example.yml`: exactly this text (entity `customer` and
  entity `orders`, schema unset; the check is entity-level, because
  columns carry no `checks` key):

  ```yaml
  version: 1
  entities:
    - name: customer
      description: A customer who places orders.
      columns:
        - name: id
          type: bigint
          primary_key: true
        - name: email
          type: string(320)
          nullable: false
          unique: true
        - name: created_at
          type: timestamp_tz
          default: current_timestamp
    - name: orders
      description: An order placed by a customer.
      columns:
        - name: id
          type: bigint
          primary_key: true
        - name: customer_id
          type: bigint
          nullable: false
          references: "ref('customer')"
        - name: amount
          type: decimal(12,2)
      checks:
        - expression: "amount >= 0"
  ```

- `profiles.yml`: for `duckdb`, profile `<name>` with target `dev`
  (`type: duckdb`, `path: <name>.duckdb`, `schema: main`); for another
  adapter, the same shape with `type: <adapter>`, `schema: <name>` and
  each of that adapter's keys below as a commented line `# <key>: <value>`,
  where the value of a secret key (`password`, `token`, `client_secret`,
  `private_key_passphrase`) is `"{{ env_var('DMT_<KEY upper-cased>') }}"`
  and every other value is `<<key>>`:
  postgres: host, port, user, password, dbname, sslmode;
  redshift: host, port, user, password, dbname;
  snowflake: account, user, password, role, warehouse, database;
  bigquery: project, location, method, keyfile;
  databricks: host, http_path, token, catalog;
  sqlserver, synapse, fabric: server, port, database, user, password, driver;
  oracle: user, password, dsn.
- `.gitignore`: `target/`, `dmt_packages/`, `*.duckdb`, `*.duckdb.wal`.
- `README.md`: the project name and the commands `dmt debug`, `dmt
  compile`, `dmt plan`, `dmt apply`, `dmt test`, `dmt docs generate`.
