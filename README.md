<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/liam-selfors/dmt/main/.github/logo-on-dark.svg">
  <img src="https://raw.githubusercontent.com/liam-selfors/dmt/main/.github/logo.svg" alt="dmt logo" width="193">
</picture>

# dmt — the data model as code

dmt does for physical data models what dbt does for transformations. You
describe entities, columns, keys, constraints and referential integrity
in YAML, compile them into a manifest, and dmt plans and applies the
DDL that makes a warehouse match, safely and repeatably, on every major
platform.

> **Alpha.** dmt is usable today on PostgreSQL and DuckDB, and
> experimental on six cloud platforms, which have never been run against
> a live server (see [Platform status](https://github.com/liam-selfors/dmt#platform-status)).
> Command-line options, the model file format and `plan.json` may still
> change between alpha releases; each change is listed in
> [CHANGELOG.md](https://github.com/liam-selfors/dmt/blob/main/CHANGELOG.md). Please report bugs and rough edges at
> https://github.com/liam-selfors/dmt/issues.

```
models/*.yml ──compile──▶ target/manifest.json
                     │
   live catalog ─────┴──diff──▶ plan (plan.json + plan.sql) ──apply──▶ warehouse
                                                                │
                                         dmt test ◀── integrity tests (FK orphans, PK/UK, checks)
```

## Features

- **Model as code**: entities, logical types, domains (reusable column
  types), templates (column bundles such as audit columns), primary,
  unique and foreign keys, checks, accepted values, defaults, identity,
  indexes, comments, tags, owners, subject areas, data classification
  and grants. Jinja `env_var()` / `var()` / `target` in config files.
- **Eight platform families**: PostgreSQL and DuckDB, supported and
  tested against a live database; and, experimental and never yet run
  against a live server, Snowflake, BigQuery, Redshift, Databricks (Unity
  Catalog), SQL Server / Azure Synapse / Microsoft Fabric, and Oracle.
  Each dialect declares a capability
  matrix, and every constraint resolves to `native`, `informational` or
  `test` enforcement (see [docs/constraint-matrix.md](https://github.com/liam-selfors/dmt/blob/main/docs/constraint-matrix.md)).
- **Safe migrations**: `dmt plan` diffs the model against the live
  catalog and classifies each change as additive, safe or destructive.
  Safe means that no data is lost. Existing rows can still refuse some
  safe changes, such as a new check, so the plan says how many can be
  refused, and each step in `plan.json` has `can_be_refused`.
  Renames use `renamed_from`. Type changes are widening or narrowing.
  When a platform cannot alter in place, dmt rebuilds the table by
  copy-and-swap. Destructive plans need `--allow-destructive`. FK
  cycles are deployed tables-first, constraints-after. Each plan step
  names the changes behind it (for a check, the old and new
  expressions), and `plan.json` carries them as structured `reasons`.
  `dmt plan --preflight` counts existing rows that would violate the
  constraints a plan adds or tightens, before anything runs.
  `dmt plan --detailed-exitcode` exits 2 when changes are pending, for
  drift detection in CI. A plan that adds a required column with no
  default to a table that has rows is refused: it exits 2, prints an
  `E501` per column and writes the refusals to `plan.json`. On DuckDB, a
  plan that would rebuild a table another table's native foreign key
  references is refused the same way with `E502`, which names the key
  and says how to apply it in two steps.
- **PostgreSQL extensions and index methods**:
  `dmt_project.yml` can declare `postgres: {extensions: [pg_trgm]}`, which
  dmt creates before any table, and an index can say
  `postgres: {method: gin, opclass: [gin_trgm_ops]}`. Other targets get a
  plain index and a warning. A changed method or operator class drops
  and re-creates the index.
- **Column defaults**: a number or boolean default is used
  exactly as written (`default: 0.10`), and `default: {sql: "..."}` is
  raw SQL for the target, compared with the database's own form of it.
- **Audited, locked deploys**: `dmt apply` takes a deploy lock, runs in a
  transaction where the platform allows, records every apply in a
  `dmt_audit` table, and writes `target/run_results.json`. After a
  successful apply it re-plans and exits 1 if anything is left to change
  (`--skip-convergence-check` turns this off). Targets accept
  `lock_timeout` and `statement_timeout` (seconds) so a migration cannot
  queue indefinitely behind a long-running query.
- **Referential integrity everywhere**: `dmt test` generates SQL for
  every constraint the platform does not enforce (or all of them with
  `--all`) and reports violating rows. Constraint fixtures
  (`fixtures/*.yml`) name rows that must be rejected or caught;
  `dmt test --fixtures` inserts them in a transaction that is always
  rolled back and reports, per target, whether the database rejected
  them, an integrity test caught them, or nothing did.
- **dbt-style workflow**: `dmt_project.yml`, `profiles.yml` (dbt
  profiles work), dbt's selector grammar (`+orders`, `tag:pii`,
  `path:`, `state:modified`), packages (`dmt deps`, `package-lock.yml`)
  and `--state` for offline comparison.
- **Interactive ERD**: `dmt docs generate && dmt docs serve` opens a
  static site with a pan-and-zoom ERD (crow's-foot notation, minimap,
  subject-area colouring), search, focus on an entity ± N hops,
  filters, path highlighting, a plan-diff overlay, a dbt lineage
  overlay and SVG/PNG export. `dmt erd export` writes Mermaid, DBML,
  PlantUML, Graphviz DOT or SVG; with `--check` it writes nothing and
  exits 1 with a diff when a committed diagram is stale.
- **dbt synergy**: `dmt dbt export` writes dbt `sources.yml` with
  `unique`, `not_null`, `relationships` and `accepted_values` tests,
  plus contract-enforced staging models (`--check` detects stale
  committed files). `dmt dbt lineage` and
  `docs generate --dbt-manifest` overlay a dbt project's lineage on
  the ERD.
- **HTTP API**: an `api` section in a model file names the tables and
  routes to serve, and `dmt export fastapi --out DIR` writes a FastAPI
  app for them, on PostgreSQL or DuckDB. It lists and reads rows, and
  runs your own Python functions as routes inside one transaction, with
  the signed-in user, the rows the path names, table locks, and declared
  refusals. `--check` exits 1 when the committed app is stale. The app
  runs without dmt.
- **Adoption**: `dmt import warehouse` reverse-engineers YAML from a live
  schema and `dmt import ddl` from DDL files. An imported schema compiles
  and plans no changes, and the import names each thing it can't describe
  ([what it writes and leaves out](https://github.com/liam-selfors/dmt/blob/main/docs/importing.md)).
  `dmt lint` applies configurable governance rules.

## Install

```
python -m venv .venv && . .venv/bin/activate
pip install biform-dmt                  # from PyPI; installs the `dmt` command
pip install 'biform-dmt[postgres]'      # plus the PostgreSQL driver
pip install 'biform-dmt[snowflake]'     # plus a cloud driver: snowflake, bigquery,
                                        # redshift, databricks, sqlserver, oracle, all
pip install 'biform-dmt[fastapi]'       # plus what an exported FastAPI app runs on
```

On macOS, with Homebrew:

```
brew install liam-selfors/dmt/dmt
```

The formula installs the same PyPI release into its own virtual
environment and uses Homebrew's `libpq` for PostgreSQL. It follows each
new release on PyPI.

From a checkout or git:

```
pip install -e .                     # from a checkout, editable
pip install .                        # from a checkout, copied
pip install "git+https://github.com/liam-selfors/dmt"   # from git
```

For a reproducible install, with every dependency (transitive ones
included) pinned by hash, install from the lockfile first:

```
pip install --require-hashes -r requirements.lock
pip install --no-deps -e .
```

The DuckDB driver is always installed; every other driver, PostgreSQL
included, is an extra. Every build ships
the generated components, so `python -m build` (or
`python tools/build_wheel.py`) gives a self-contained wheel. A tool built
on dmt depends on the published package with an exact pin, for example
`biform-dmt==<version>`, and moves the pin when a new release is out; a
git install is only for trying unreleased changes.

## Quick start

```
dmt init shop && cd shop
dmt debug                     # check the profile and connection
dmt compile                   # validate and write target/manifest.json
dmt plan                      # show the DDL that would run
dmt apply                     # deploy it
dmt test                      # check constraints the platform does not enforce
dmt docs generate && dmt docs serve
```

A larger example, with four schemas, an FK cycle, self-references,
composite keys, domains, a template and a local package of conformed
dimensions, is in [examples/jaffle_enterprise](https://github.com/liam-selfors/dmt/tree/main/examples/jaffle_enterprise).

The model file format is described in [docs/model-format.md](https://github.com/liam-selfors/dmt/blob/main/docs/model-format.md).

## Adopt an existing database

To bring tables that already exist under dmt, import them as model
files and check that the plan is empty before you change anything.
This example uses PostgreSQL:

```
dmt init shop --adapter postgres && cd shop
rm models/example.yml          # the example would be a new table
# edit profiles.yml: host, port, user, password, dbname, and schema: public
dmt debug                      # Connection test: OK
dmt import warehouse --schema public --out models
dmt compile
dmt plan                       # should print "No changes."
dmt apply                      # records the model in dmt_audit; changes nothing
```

`dmt import warehouse` writes one file per table under
`models/<schema>/`, with columns, keys, foreign keys, checks, indexes and
comments. `--no-constraint-names` leaves out the database's constraint
names. Without it the files keep names such as `orders_pkey`, so the
plan matches them exactly. Import never writes `dmt_project.yml`. If a
table uses a PostgreSQL extension, the import says so, and you add it
under `postgres: extensions` yourself.

`dmt plan` must print `No changes.` before the model is trusted. A step
in that first plan means the model and the database disagree, and
applying it would change a table that was fine. Edit the model until the
plan is empty, and don't use `--allow-destructive` to get past it. The
import prints a line for each thing it can't describe, such as a
generated column or a partial index, and the plan leaves those alone; see
[docs/importing.md](https://github.com/liam-selfors/dmt/blob/main/docs/importing.md).

The first `dmt apply` has nothing to change, but it creates the
`dmt_audit` and `dmt_deploy_lock` tables and records the model there.
Later plans read that record as the previous model. To keep those tables
out of the application's schema, set `defaults: {audit_schema: dmt_meta}`
in `dmt_project.yml` before the first apply.

From then on, change the model and run `dmt plan` and `dmt apply` as
usual. Adding a column, for example, plans one additive step:

```
-- [1] additive: add column public.customer.phone
ALTER TABLE public.customer ADD COLUMN phone VARCHAR(40);
Plan: 1 to add, 0 safe, 0 destructive
```

## Commands

| Command | What it does |
| --- | --- |
| `dmt init NAME [--adapter TYPE]` | Scaffold a project |
| `dmt debug` | Show the resolved profile and test the connection |
| `dmt deps [--upgrade]` | Install packages from `packages.yml` |
| `dmt parse` / `dmt compile` | Validate model files and write the manifest |
| `dmt schema` | Print the JSON Schema of the model file format |
| `dmt ls [-s SEL]` | List selected nodes |
| `dmt lint` | Run governance rules |
| `dmt plan [--offline] [--state DIR] [--preflight] [--detailed-exitcode]` | Diff against the target and write `plan.json` / `plan.sql` |
| `dmt apply [--allow-destructive] [--plan FILE] [--break-lock] [--preflight] [--skip-convergence-check]` | Deploy, then confirm a fresh plan is empty |
| `dmt test [--all] [--sample-size N]` / `dmt test --fixtures` | Run integrity tests, or the constraint fixtures |
| `dmt unlock` | Release a stale deploy lock |
| `dmt import warehouse` / `dmt import ddl` | Reverse-engineer models |
| `dmt dbt export` / `dmt dbt lineage` | dbt interop |
| `dmt export fastapi --out DIR [--overwrite] [--check]` | Write a FastAPI app that serves the model |
| `dmt docs generate` / `dmt docs serve` / `dmt erd export` | Documentation and ERDs |
| `dmt conformance` | Round-trip a reference model against a target (CI for a new platform) |
| `dmt clean` | Remove `target/` and installed packages |

Exit codes: `0` success; `1` a failure was found (compile error, failed
test, failed step); `2` refused by policy (destructive plan, held lock);
`3` usage or configuration error; `4` connection error. With
`--detailed-exitcode`, `dmt plan` exits `2` when the plan has changes.

## Constraint fixtures

Fixture files under `fixture-paths` (default `fixtures/`) prove that bad
rows cannot get in unnoticed on each target:

```yaml
# fixtures/sales.yml
version: 1
fixtures:
  - name: one_customer
    insert:
      customer: [{customer_id: 1, email: a@example.com}]
    expect: accepted
  - name: orphan_order
    setup: [one_customer]          # inserted first
    insert:
      orders: [{order_id: 1, customer_id: 99}]
    expect: rejected_or_caught     # rejected | caught | rejected_or_caught | accepted
    constraint: fk_orders_customer # optional: the constraint expected to stop it
```

`dmt test --fixtures` runs each fixture in its own transaction and always
rolls it back. A fixture is `rejected` when the database refuses a row,
`caught` when an integrity test reports more violating rows than before,
and `accepted` otherwise. BigQuery and Databricks are not supported,
because dmt has no transaction to roll back there.

## Platform status

| Platform | Status | What is verified |
| --- | --- | --- |
| PostgreSQL | **Supported** | Golden DDL tests, and end to end against a live database in CI |
| DuckDB | **Supported** | Golden DDL tests, and end to end against a live database in CI |
| Snowflake | Experimental | Golden DDL tests; introspection against fake driver results |
| BigQuery | Experimental | Golden DDL tests; introspection against fake driver results |
| Redshift | Experimental | Golden DDL tests; introspection against fake driver results |
| Databricks (Unity Catalog) | Experimental | Golden DDL tests; introspection against fake driver results |
| SQL Server / Azure Synapse / Microsoft Fabric | Experimental | Golden DDL tests; introspection against fake driver results |
| Oracle | Experimental | Golden DDL tests; introspection against fake driver results |

Golden DDL tests are parsed with sqlglot. An experimental platform has
never been run against a live account by the dmt project. Before you
rely on one, run `dmt conformance --target <cloud target>` against a
scratch account. It deploys a reference model, introspects it, checks
that a second plan is empty, inserts valid and orphan rows, runs the
integrity tests and cleans up. A platform becomes Supported once that
run passes against a live account; reports of a passing (or failing)
run are very welcome as issues.

## Known limitations

- **DuckDB foreign keys** resolve to `test` by default. DuckDB cannot add
  or drop a foreign key after a table exists, and it blocks `ALTER` on
  referenced tables. A key with `enforcement: native` is declared when
  its table is created; removing it, or setting it to `test`, rebuilds
  the table with every row copied, which the plan classes as safe and
  names ([D15](https://github.com/liam-selfors/dmt/blob/main/specs/decisions/D15.md)). A plan that would rebuild a table such a key references
  is refused with `E502` and the steps to take.
- **An exported app on DuckDB** therefore accepts a row whose referenced
  row is missing, unless the foreign key says `enforcement: native`.
- **Exported apps** read tables and run bound functions. Generated
  create, update and delete routes, and rows owned by a user, are
  refused by `dmt compile` as not supported yet.
- **Rebuilding an index** (after its columns, method or operator class
  change) drops it and creates it again, which blocks writes to the table
  while it runs. On a large table, plan for that.
- **Extensions** are only ever created, never dropped, altered or moved.
  Creating one needs the right to do so on the database.
- **Rights on PostgreSQL:** applying to schemas that already exist needs
  only CREATE and USAGE on those schemas. Creating a schema needs CREATE
  on the database, and `dmt apply` names the `GRANT` when it's missing.
- **Package schemas** are set from the root project
  (`models: {<package>: {+schema: ...}}`). A package's own
  `dmt_project.yml` defaults do not apply.
- **DuckDB in-place changes** are limited. Dropping or changing a
  constraint rebuilds the table, which counts as destructive, unless
  the change only adds values to a list such as `accepted_values` or
  only removes foreign keys.

## How this repository is built

dmt is developed spec-first with
[hotdocs](https://github.com/liam-selfors/hotdocs). `specs/` is the
source of truth. `gen/` (the components) and `verification/` (their
tests) are generated from it and never edited by hand. Each component
must pass its acceptance tests, a mutation score of at least 0.8, and
license and secret scans. `tools/` and `examples/` are hand-written.

CI (`.github/workflows/ci.yml`) runs the acceptance tests with plain
pytest on every Python version the package supports (see `pyproject.toml`) against a live PostgreSQL, and installs a
freshly built wheel to run the quick start. Tests that need the hotdocs
browser or asset driver are skipped there and run under `hotdocs verify`.
To run the same suite locally:

```
PYTHONPATH=tools python -m pytest -p ci_pytest_plugin --import-mode=importlib verification
```

## License

Apache-2.0. See [LICENSE](https://github.com/liam-selfors/dmt/blob/main/LICENSE).
