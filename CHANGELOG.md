# Changelog

All notable changes to dmt are listed here. dmt follows
[PEP 440](https://peps.python.org/pep-0440/) versions; while it is in
alpha (`0.1.0aN`), any release may change command-line options, the
model file format or `plan.json`, and each such change is called out
below.

## Unreleased

### Changed
- `safe` now has one meaning: the change loses no data (D20). A
  constraint added to an existing table is `safe`, as making a column NOT
  NULL already was. It used to be `additive`, so a CI gate that lets only
  `additive` plans through now stops on one. Each step in `plan.json` has
  `can_be_refused`, true when existing rows can make it fail, and the plan
  summary counts those changes: `Plan: 0 to add, 3 safe, 0 destructive (2
  can be refused by existing rows)`. What needs `--allow-destructive` is
  the same as before.
- A plan no longer drops or changes what a model can't describe: a
  generated column, a column of a type dmt has no logical type for, an
  expression or partial index, and the keys, checks and foreign keys that
  need one. `plan.json` lists them under `unmanaged`. Before, leaving such
  a column out of the model planned a destructive drop. What dmt deployed
  itself is still dropped when the model no longer has it, and a rebuild
  that would lose one is destructive and says so (D21).
  On a database that keeps no constraint names, such as DuckDB, a check
  that doesn't parse is dropped only when it takes the place of a check
  dmt deployed; when dmt can't tell which one that is, the plan leaves
  them and warns that an old check may still be enforced.
- A PostgreSQL `serial` column counts as an identity column, so a model
  with `identity: true` plans it without a warning (#80).
- On a `postgres` target, a check may use PostgreSQL's own operators, such
  as `~`, and two tables may each have a check or foreign key of the same
  name.
- `dmt plan` and `dmt apply` of a project with no entities exit 1 and
  point to `dmt import warehouse`. On PostgreSQL they failed with a raw
  SQL error, and on DuckDB the plan said "No changes." (#89).

### Fixed
- `dmt import warehouse` writes models that always compile, and a plan
  right after it has no changes. `serial` becomes `identity: true`, a
  default such as `gen_random_uuid()` becomes `{sql: ...}`, an enum type
  becomes `string` with `accepted_values` while the column keeps its type,
  and each thing left out, such as a generated column, a view or a partial
  index, is named on standard error (D21, #80). A partial index used to
  be imported as a plain one.
- A check that dmt made from `accepted_values` is imported as
  `accepted_values`, and a check written exactly as the database prints it
  plans no change (#79).
- A text default is written as `default: "'new'"`, no longer as
  `default: '''new'''`.

## 0.1.0a15 (2026-12-27)

### Changed
- On PostgreSQL a plan no longer creates a schema that already exists, so
  a role with CREATE on an existing schema can apply without CREATE on the
  database. When that right is missing for a new schema, `dmt apply` says
  which `GRANT` an administrator can run (D19). The extension hint after a
  failed `CREATE EXTENSION` is shown only for a permission error.
  A schema counts as existing only when it is the one the SQL refers to:
  `schema: Sales` refers to `sales`, as PostgreSQL folds it, so a stored
  `"Sales"` doesn't count and `sales` is created as before.
- After `dmt apply --select`, the convergence message says it covers the
  selected entities. `dmt import --help` and `dmt dbt --help` describe
  their subcommands, and counts of one read "1 relationship" and
  "1 existing row violates".

## 0.1.0a14 (2026-12-26)

### Added
- PostgreSQL extensions and index methods: `postgres: {extensions: [...]}`
  in `dmt_project.yml`, and `postgres: {method, opclass}` on an index. A
  missing extension is created before any table; an operator class
  outside the search path is written schema-qualified; import reads both
  (D18, #75).
- Python 3.14 is supported, and CI runs the tests on it.
- A column default can be raw SQL for the target: `default: {sql: "gen_random_uuid()"}`.
  It is written into `DEFAULT` as given and compared with the database's own
  form of the default. Compile refuses a raw default that holds `;`, `--` or
  `/*` outside a string literal. When an apply leaves a raw default
  unconverged, it prints the exact line to put in the model (D16).

### Changed
- Unquoted numbers and booleans are accepted as defaults and used as
  written (`default: 0.10` stays `0.10`); `yes`, `no`, `on` and `off` must
  be quoted (#82). A number with a leading zero (`010`) is refused, since
  YAML versions read it differently, and `default: null` means no default.
  A number default is compared with the database's by exact decimal value,
  so `1e-7` matches PostgreSQL's `0.0000001`.
- The model file JSON Schema's `$id` is now
  `https://github.com/liam-selfors/dmt/schemas/model-file/v1.json`.

### Fixed
- `dmt import warehouse` no longer imports dmt's own `dmt_audit` and
  `dmt_deploy_lock` tables, and keeps index names on DuckDB (they were
  left out with the constraint names DuckDB doesn't keep), so importing a
  database dmt deployed and planning again shows no changes. With
  `--no-constraint-names`, index names are left out too (#73).
- With quoting off, a table, column or index created with a name the
  database stores differently from its unquoted form, such as
  PostgreSQL's `"Customer"`, is now quoted wherever dmt writes it: plans,
  foreign keys, indexes, renames, `dmt test` and the row checks before an
  apply. Other names render as before. Two columns, constraints or
  indexes whose names differ only in case are told apart by exact
  spelling, and the plan refuses a model name that matches neither
  exactly. Tables whose names differ only in case are left alone and
  listed as unmanaged, and a model that names one of them is refused;
  `dmt import warehouse` imports neither and says why (#81).

## 0.1.0a13 (2026-12-23)

### Fixed
- On DuckDB, a native foreign key whose enforcement is set to `test`, or
  that is removed from the model, is now removed: the referencing table
  is rebuilt without it, its rows copied, and the plan says so and names
  the key. Before, the key silently stayed in the database, or the plan
  failed with `drop_constraint is not supported on duckdb`. The rebuild
  is classified `safe`, as dropping a foreign key is on PostgreSQL. A
  check or unique key that DuckDB keeps for the same reason is now a plan
  warning. E502's advice is now `dmt apply --select <entity>` instead of
  rebuilding a table by hand, and a self-referencing key never triggers
  it. `dmt import warehouse` on DuckDB now writes `enforcement: native`
  on the foreign keys it finds, so a fresh import plans no change (#65,
  D15).

## 0.1.0a12 (2026-12-23)

### Fixed
- On DuckDB, a plan that changes a table a native foreign key depends on
  (such as adding a NOT NULL column to, or rebuilding, the referenced
  table, or dropping a column of the referencing one) is now refused at
  plan time with `E502`, a `refusals` entry in `plan.json` and exit 2,
  instead of failing partway through `dmt apply`. The message names the
  key and the referencing table and says how to get past it (#63).

### Changed
- Development now uses hotdocs 0.1.0a5. Every component was re-verified
  under it with no change to generated code or tests; only the provenance
  records moved to its hash formula.

## 0.1.0a11 (2026-12-23)

### Fixed
- On DuckDB, adding a NOT NULL column (with or without a default) to a
  table that has an index no longer fails at apply. DuckDB refuses that
  ALTER while a `CREATE INDEX` index depends on the table, so the plan now
  drops the table's indexes before it and recreates them after, as it
  already did for renames, drops, type changes and nullability changes.
  The steps are in the plan, the table's rows are not copied, and a
  failure rolls the dropped indexes back (#62).

## 0.1.0a10 (2026-12-22)

### Fixed
- On DuckDB, rebuilding a table that has an identity column kept the old
  rows' values but started a new sequence at 1, so the next insert failed
  with a duplicate key. A rebuild now keeps the table's sequence, named
  after the table, and advances a new one past the copied values.
  Dropping an identity column drops its sequence, and sequences left with
  a `__dmt_new` name by earlier rebuilds are removed (#58).
- A convergence report on DuckDB labels a column drop `[1-2]`, because
  the drop now has two statements.

## 0.1.0a9 (2026-12-22)

### Fixed
- Adding an identity column to an existing DuckDB table no longer fails at
  apply. A nullable one is added through its sequence. A required one is
  added by rebuilding the table, which numbers the existing rows from the
  sequence; that rebuild is classified safe, so it needs no
  `--allow-destructive` (#48).
- An exported app no longer runs a route when the client disconnects
  partway through a chunked request body; the request ends without a
  response (#54).

## 0.1.0a8 (2026-12-22)

### Added
- An `api` section in a model file, and `dmt export fastapi`, which writes
  a FastAPI app from it for PostgreSQL and DuckDB: list and get routes
  for tables, and routes bound to your own Python functions with the
  signed-in user, guards, path rows, table locks, retries and declared
  refusals (#32).
- A `fastapi` extra with the packages an exported app runs on.
  It has no ASGI server; serve the app with one of your choice, such as
  uvicorn.

### Changed
- `dmt --version` and the `dmt_version` in `manifest.json` come from
  `pyproject.toml` in a source checkout, or else from the installed
  distribution, instead of a version written into the code, so a
  release changes no component (D14, #52).
- Compile diagnostics are reworded. E216 is now one line,
  `check <name> of <entity> is not valid SQL: <expression>`, without
  the parser's own multi-line text.

## 0.1.0a7 (2026-12-22)

### Changed
- A plan refused because it adds a required column with no default to a
  table that has rows now exits 2, the code for a refusal by policy,
  instead of 1. Each refused column is printed as
  `<model file>: error E501: Cannot add ...`, and `target/plan.json` is
  written with a `refusals` list (`code`, `relation_key`, `column`,
  `path`, `message`) and no `steps`; no `plan.sql` is written.
  `dmt apply --plan` on that file refuses too (#50).
- `dmt debug` prints one lowercase `key: value` line per item, and a
  refused destructive apply starts with `error:`. `manifest.json` keeps
  the order in which `defaults` were set instead of sorting them.

## 0.1.0a6 (2026-12-22)

### Changed
- `dmt plan` (exit 1) and `dmt apply` (exit 2) refuse to add a column
  that is `nullable: false` and has no `default` to a table that has
  rows, and say what to do. The plan used to show it as additive and the
  apply failed at that step (#42).
- Some compile errors, the `fk-index` lint warning and `dmt debug` are
  worded differently; codes, paths, lines and exit codes are unchanged.

### Fixed
- A column added with a `description` gets its comment in the same plan,
  so one apply converges (#42).
- A model file that fails to render is reported as
  `models/h.yml: error E101: ...` instead of `models/h.yml:None: ...` (#47).
- `accepted_values` works on a column whose name has to be quoted, such
  as `group`; the check used to be invalid SQL (#44).
- An unquoted `off` in `lint.rules`, which YAML reads as `false`, turns
  the rule off (#45).
- ERD layouts are large enough for every line, so a foreign key to its
  own table is no longer cut off in the last column, and a line that
  passes a column goes between its tables instead of through them (#39).
- The manifest's `defaults` carry `constraint_validation`, as specified;
  it was left out.

## 0.1.0a5 (2026-12-21)

### Security
- Model files are rendered in a sandbox, and text that importers or the
  dbt export copy from elsewhere is escaped, so it can't run template
  code. Model files keep `env_var`, `var` and `target`; Jinja's default
  globals, such as `range`, are no longer defined.
- `dmt import warehouse` and `dmt import ddl` write comments, defaults
  and expressions so that they compile back to exactly the text the
  database or file held. `dmt dbt export` does the same for dbt.

## 0.1.0a4 (2026-12-21)

### Fixed
- On DuckDB, two checks on one column no longer leave every plan with a
  destructive rebuild of the table. DuckDB gives both checks one name,
  and 0.1.0a3 read back only the first. If 0.1.0a3 planned such a
  rebuild, it is not needed; do not apply it (#41).
- `dmt import warehouse` on DuckDB imports every check on a column again;
  0.1.0a3 left out all but the first. Import again if you imported a
  DuckDB schema with 0.1.0a3 (#41).
- On DuckDB, unique keys or foreign keys that DuckDB gives one name, such
  as unique keys on `(a_b, c)` and `(a, b_c)`, are read back separately
  (#41).
- On PostgreSQL, a check or index whose name is longer than 63
  characters no longer comes back in every plan. Names are compared as
  the platform stores them, so nothing deployed is renamed (#38).
- `dmt compile` refuses two names that the platform would cut to the
  same name (`E303`).

## 0.1.0a3 (2026-12-21)

### Added
- `defaults: {constraint_validation: deferred}` in `dmt_project.yml`. On
  PostgreSQL, foreign keys and checks added to existing tables are added
  `NOT VALID` and validated after the apply commits, so writes are not
  blocked while the existing rows are scanned (#7).
- `dmt apply` ends as `partial` (exit 1) when only such a validation
  fails. The constraint stays in place for new rows, and the next
  `dmt plan` shows the validation still to do.
- A `require-fixture` lint rule for constraints no fixture names (#5).

### Changed
- The PostgreSQL driver is an extra, like the cloud drivers: install
  `biform-dmt[postgres]` to use a postgres target. A plain install no
  longer carries psycopg-binary's bundled libraries, which broke
  Homebrew installs (#33).
- `plan.json` can hold a new last phase, `validate`, and `create_schema`
  steps now have a `relation_key`.

### Fixed
- A new table with a foreign key in a cycle gets all of its foreign keys.
  The ones outside the cycle used to be left out.
- A table that is renamed and rebuilt in one plan is copied from its new
  name. The copy used to read the old name, which no longer existed.
- Plan errors for tables that cannot be created name each table.
- Adding values to `accepted_values` on an existing DuckDB table applies
  without `--allow-destructive`. The table is still rebuilt by copy, but
  no existing row can be lost or rejected. Removing a value stays
  destructive (#25).

## 0.1.0a2 (2026-12-20)

### Added
- Builds ship dmt's `specs/` next to `gen/`, and the package declares a
  `hotdocs.projects` entry point, so a hotdocs project can declare dmt
  as an upstream and depend on its components (hotdocs D415).

## 0.1.0a1 (2026-12-20)

First public alpha.

### Supported platforms
- PostgreSQL and DuckDB are supported and tested end to end in CI.
- Snowflake, BigQuery, Redshift, Databricks, SQL Server / Synapse /
  Fabric and Oracle are experimental: golden DDL tests only, until
  `dmt conformance` passes against a live account.

### Highlights
- Model as code: entities, logical types, domains, templates, keys,
  checks, accepted values, defaults, identity, indexes, comments, tags,
  owners, subject areas, classification and grants, in YAML.
- `dmt plan` / `dmt apply`: diff against the live catalog, additive /
  safe / destructive classification, renames, copy-and-swap rebuilds,
  `--preflight` row checks, `--detailed-exitcode`, deploy lock, audit
  table, convergence check, `lock_timeout` / `statement_timeout`.
- Plan and apply output count changes, not SQL statements (#10).
- `dmt test` integrity tests, and `dmt test --fixtures` constraint
  fixtures (#5).
- Snowflake CHECK constraints can be enforced natively (opt-in) (#11).
- Interactive ERD site, and `dmt erd export` to Mermaid, DBML, PlantUML,
  DOT and SVG with `--check` (#2, #6).
- dbt interop: `dmt dbt export`, `dmt dbt lineage`.
- Reverse engineering: `dmt import warehouse`, `dmt import ddl`.

### Fixed
- Changing the columns of an index while keeping its name no longer
  fails on apply (#14).
- `pip install` from a checkout or git URL installs a working `dmt`
  (#8).
- DuckDB multi-clause checks no longer trigger a rebuild on every
  re-plan (#1).

### Packaging
- Published on PyPI as `biform-dmt`; Python 3.11 to 3.13.
- `requirements.lock` pins every runtime dependency with hashes.
