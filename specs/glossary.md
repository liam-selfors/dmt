# Glossary

Canonical vocabulary for this project's specs: every spec uses these terms as defined here.

- **dmt** — the data modelling tool this corpus specifies: a model-as-code
  compiler and deployer for warehouse schemas, run as the `dmt` command.
- **Project** — a directory holding a `dmt_project.yml` file; the unit
  `dmt` compiles. Its layout and config keys are defined by `project-config`'s interface data documents.
- **Profile** — a named entry of `profiles.yml` holding one or more
  targets; the same file shape dbt uses.
- **Target** — one named connection configuration inside a profile: an
  adapter `type` plus that adapter's connection keys and a default
  `schema`.
- **Adapter type** — the `type` value of a target. Exactly one of
  `snowflake`, `bigquery`, `redshift`, `databricks`, `sqlserver`,
  `synapse`, `fabric`, `postgres`, `oracle`, `duckdb`.
- **Dialect** — the component that renders SQL for one adapter family and
  declares its capabilities. `sqlserver`, `synapse` and `fabric` share the
  `tsql` dialect as three variants; every other adapter type has a dialect
  of the same name.
- **Model file** — a YAML file under a project's model paths holding
  `entities`, `domains`, `templates` and/or `sources`, in the format defined by `model-schema`'s interface data documents (`ModelFile.md` and its siblings).
- **Entity** — one table the project owns and deploys: its columns, keys,
  constraints, indexes, physical options, grants and documentation.
- **Source table** — a table the project references but does not deploy,
  declared under `sources`; it may be the target of a foreign key.
- **Node** — an entity or a source table.
- **Unique id** — a node's stable identifier: `entity.<package>.<name>`
  for an entity, `source.<package>.<source>.<table>` for a source table,
  where `<package>` is the name of the project or installed package that
  declares it.
- **Logical type** — a column type in dmt's platform-neutral type
  language, defined by `type-system`; its canonical text form is what a
  manifest stores.
- **Physical type** — the platform type text a dialect renders a logical
  type to.
- **Domain** — a named, reusable column definition (type plus optional
  nullability, checks, classification and description) a column adopts
  with `domain:` instead of `type:`.
- **Template** — a named list of columns an entity includes with
  `templates:`; its columns are appended after the entity's own.
- **Constraint** — a primary key, unique key, foreign key, check or
  not-null rule on an entity.
- **Enforcement mode** — how a constraint is upheld on a given target:
  `native` (the platform rejects violating rows), `informational` (declared
  to the platform, which does not check it), or `test` (not declared to
  the platform at all; upheld only by `dmt test`). A constraint is covered
  by `dmt test` whenever its mode is not `native`.
- **Capability matrix** — a dialect's declaration, per constraint kind,
  of which enforcement modes it supports, plus its other DDL capabilities.
- **Manifest** — the compiled, fully resolved model of a project: every
  node with every reference, domain and template resolved, serialized as
  `target/manifest.json`.
- **Catalog** — the actual state of a target schema set, as read by
  introspection, expressed with the same node shapes a manifest uses.
- **Change set** — the list of differences between a desired manifest and
  an actual catalog, each classified as `additive`, `safe`, or
  `destructive`.
- **Plan** — an ordered list of SQL statements that turns the catalog
  into the manifest on one target, with each step's change class, written
  as `target/plan.json`.
- **Plan change** — a run of consecutive plan steps that share description,
  kind, classification and unique id (`migration-planner` `group_steps`).
  A step is one SQL statement; a change is what `dmt plan` and `dmt apply`
  label (`[i]` or `[i-j]`), count and report, so one change rendered as
  several statements is reported once.
- **Destructive change** — a change that can lose data or break readers:
  dropping a table or column, narrowing a type, or rebuilding a table.
  A plan containing one is applied only with `--allow-destructive`.
- **Integrity test** — a generated SQL query that returns violating rows
  of one constraint; zero rows means the test passes.
- **Selector** — a dbt-style expression choosing nodes, defined by
  `selector-engine`.
- **Run results** — `target/run_results.json`, the per-step outcome record
  of an `apply` or `test` invocation.
- **ERD graph** — the node/edge structure `erd-graph` builds from a
  manifest for diagrams: one node per entity or source table, one edge per
  foreign key.
- **Dependency loading** — how one component reaches another at run time:
  by file path, from `<repo_root>/gen/<slug>/` when that directory exists,
  otherwise from the same path under the tool root (the parent of the
  nearest directory named `gen` above the loading module's own file),
  never by a bare `import` of the dependency's module name. The search
  for a `gen` directory stops at the filesystem root. When `sys.modules`
  already holds a module under the dependency's module name whose
  `__file__` resolves to the same file, that module is used and the file
  is not executed again; otherwise the newly loaded module is stored in
  `sys.modules` under that name. Every component therefore shares one
  copy of each dependency, and its classes.
- **Target directory** — `<project>/<target-path>/` (default `target/`),
  where dmt writes its artifacts: `manifest.json` (compile), `plan.json`
  and `plan.sql` (plan), `run_results.json` (apply, test),
  `catalog.json` (docs generate) and `docs/` (docs generate). Every JSON
  artifact carries the `metadata` block that `manifest-types`'
  `new_metadata` returns.
- **Exit code** — every `dmt` verb exits `0` on success; `1` when the
  command ran and found a failure (compile error, lint error, failed
  test, failed step); `2` when refused by policy (a destructive plan
  without `--allow-destructive`, a held deploy lock); `3` on a usage or
  configuration error; `4` on a warehouse connection error.
- **Minimal project** — a project directory whose `dmt_project.yml`
  contains exactly the two lines `name: <name>` and `config-version: 1`
  and nothing else. An acceptance criterion that says "a minimal project
  "<name>"" means exactly this file; any further keys it lists are added
  to it.
- **Audit tables** — the two tables dmt itself keeps in a target's audit
  schema: `dmt_audit` (one row per apply, holding the applied manifest
  of a successful apply) and `dmt_deploy_lock` (the deploy lock). They
  are never part of a manifest, never diffed, dropped or reported as
  unmanaged.
- **Previous manifest** — the manifest recorded by the most recent
  successful apply of the same project to the same target (read from
  `dmt_audit`), or the manifest of a `--state` directory; `None` before
  the first apply. Its entities are the relations dmt manages there.
- **Change classification** — `additive` (creates something new; no
  existing data or reader is affected), `safe` (alters existing objects
  without losing data, e.g. widening a type, adding or dropping a
  constraint, renaming via `renamed_from`), or `destructive` (see
  "Destructive change").

- **Template escaping** — how dmt writes text it copies from somewhere
  other than the project author (a database, a DDL file, a model) into a
  file that Jinja renders: each `{{`, `{%` and `{#` in it, found scanning left to right, is written as `{{ '{{' }}`, `{{ '{%' }}` or `{{ '{#' }}`. Rendering the
  file gives back the text exactly, and nothing in it runs as template
  code.
