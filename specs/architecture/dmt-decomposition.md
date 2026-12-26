---
id: arch-dmt-decomposition
title: dmt Component Decomposition
status: draft
owners: [dmt-core]
---

# dmt Component Decomposition

## Purpose

The one place dmt's component decomposition is declared and changed.
Components are a flat namespace; the layers below are for reading only.

## Layers and components

| Layer | Component | Purpose | `depends_on` |
| --- | --- | --- | --- |
| foundation | `dmt-logging` | Structured text/JSON event logging with secret redaction. | — |
| foundation | `type-system` | Logical types: parse, canonical text, change classification, FK compatibility. | — |
| foundation | `manifest-types` | Node/Manifest data classes, JSON (de)serialization, artifact metadata, checksums. | — |
| foundation | `project-config` | `dmt_project.yml`, `profiles.yml`, Jinja rendering, folder config. | `dmt-logging` |
| compile | `model-file-loader` | Discovers model files of the project and installed packages; renders and parses them with line positions. | `project-config` |
| compile | `model-schema` | Structural validation of one parsed model file against the version-1 format. | — |
| compile | `model-compiler` | Resolves domains, templates, refs and defaults into a validated Manifest. | `model-file-loader`, `model-schema`, `type-system`, `manifest-types`, `project-config`, `api-compiler`, `api-types` |
| compile | `dependency-graph` | FK graph over a manifest: deploy order, cycles, neighbourhoods. | `manifest-types` |
| compile | `state-compare` | Node-level comparison of two manifests (new / modified / removed). | `manifest-types` |
| compile | `selector-engine` | dbt-style `--select`/`--exclude` evaluation. | `dependency-graph`, `state-compare`, `manifest-types` |
| compile | `package-manager` | `packages.yml` install and lock. | `project-config` |
| compile | `model-linter` | Configurable governance rules over a manifest. | `manifest-types` |
| dialect | `dialect-core` | Dialect protocol, capability matrix, enforcement resolution, shared SQL rendering helpers. | `manifest-types`, `type-system` |
| dialect | `dialect-postgres`, `dialect-duckdb`, `dialect-snowflake`, `dialect-bigquery`, `dialect-redshift`, `dialect-databricks`, `dialect-tsql`, `dialect-oracle` | One adapter family each: type mapping, DDL, introspection queries, integrity-test SQL. | `dialect-core`, `manifest-types` |
| dialect | `dialect-registry` | Maps an adapter type to its dialect object. | `dialect-postgres`, `dialect-duckdb`, `dialect-snowflake`, `dialect-bigquery`, `dialect-redshift`, `dialect-databricks`, `dialect-tsql`, `dialect-oracle` |
| runtime | `connectors` | Opens a DB-API connection for a target; uniform execute/fetch. | `project-config`, `dmt-logging` |
| runtime | `catalog-introspector` | Reads a target's actual state into a Catalog. | `connectors`, `dialect-core`, `manifest-types` |
| runtime | `diff-engine` | Manifest vs Catalog → classified ChangeSet. | `manifest-types`, `type-system`, `dialect-core` |
| runtime | `migration-planner` | ChangeSet → ordered, dialect-rendered Plan. | `diff-engine`, `dependency-graph`, `dialect-core`, `manifest-types` |
| runtime | `deploy-executor` | Applies a Plan: lock, audit, run results. | `migration-planner`, `connectors`, `dialect-core`, `manifest-types`, `dmt-logging` |
| runtime | `integrity-tests` | Builds and runs integrity tests; reports results. | `dialect-core`, `manifest-types` |
| runtime | `constraint-fixtures` | Loads fixture files and runs each one in a transaction that is rolled back: rejected, caught or accepted. | `manifest-types`, `dialect-core`, `integrity-tests` |
| interop | `reverse-engineer` | Catalog → model files. | `manifest-types`, `model-schema`, `model-compiler` |
| interop | `ddl-importer` | DDL text → Catalog (via sqlglot). | `manifest-types`, `dialect-registry` |
| interop | `dbt-exporter` | Manifest → dbt sources and model contract YAML. | `manifest-types`, `dialect-core` |
| interop | `dbt-importer` | dbt `manifest.json` → lineage overlay. | — |
| erd | `erd-graph` | Manifest (+ plan, + dbt lineage) → ERD graph. | `manifest-types` |
| erd | `erd-layout` | Deterministic layered layout of an ERD graph. | `erd-graph` |
| erd | `erd-exporters` | Mermaid, DBML, PlantUML, DOT, SVG. | `erd-graph`, `erd-layout` |
| erd | `erd-viewer-render` | Viewer JS: SVG scene, pan/zoom, minimap. | `erd-graph`, `erd-layout` |
| erd | `erd-viewer-interact` | Viewer JS: search, focus, filters, overlays, export. | `erd-graph`, `erd-layout`, `erd-viewer-render` |
| erd | `docs-site` | Static docs site with embedded graph, catalog pages and viewer. | `erd-graph`, `erd-layout`, `erd-viewer-render`, `erd-viewer-interact`, `manifest-types` |
| erd | `docs-server` | Local HTTP server for the docs site. | — |
| api | `api-types` | Data classes of a compiled API and the JSON form the manifest stores. | — |
| api | `api-compiler` | A model file's `api` section → a compiled API, every reference resolved. | `api-types`, `model-schema`, `manifest-types`, `type-system` |
| api | `fastapi-models` | `models.py` (Pydantic) and `tables.py` (SQLAlchemy) of a generated app. | `api-types`, `manifest-types`, `type-system`, `dialect-core` |
| api | `fastapi-runtime` | The text of `runtime.py`: one request in one transaction, refusals as HTTP answers. | — |
| api | `fastapi-routes` | `resources.py`, `routes.py` and `app.py` of a generated app. | `api-types`, `manifest-types`, `fastapi-models`, `fastapi-runtime` |
| api | `fastapi-exporter` | Every file of a generated app for one manifest and target. | `api-types`, `manifest-types`, `fastapi-models`, `fastapi-runtime`, `fastapi-routes`, `dialect-core` |
| tasks | `compile-task` | `parse`, `compile`, `ls`, `lint`, `deps` verbs. | `project-config`, `model-file-loader`, `model-schema`, `model-compiler`, `selector-engine`, `state-compare`, `model-linter`, `constraint-fixtures`, `package-manager`, `manifest-types`, `dialect-registry`, `dialect-core`, `dmt-logging` |
| tasks | `deploy-task` | `debug`, `plan`, `apply`, `test` verbs. | `compile-task`, `connectors`, `catalog-introspector`, `migration-planner`, `deploy-executor`, `integrity-tests`, `selector-engine`, `state-compare`, `dialect-core`, `manifest-types` |
| tasks | `interop-task` | `import`, `dbt` verbs. | `compile-task`, `connectors`, `catalog-introspector`, `reverse-engineer`, `ddl-importer`, `dbt-exporter`, `dbt-importer`, `dialect-registry` |
| tasks | `docs-task` | `docs`, `erd` verbs. | `compile-task`, `connectors`, `catalog-introspector`, `docs-site`, `docs-server`, `erd-graph`, `erd-exporters`, `dbt-importer`, `selector-engine`, `migration-planner` |
| tasks | `export-task` | `export fastapi` verb, with `--check`. | `compile-task`, `model-schema`, `dialect-registry`, `fastapi-exporter` |
| tasks | `conformance-task` | `conformance` verb: scratch-schema round trip. | `compile-task`, `connectors`, `catalog-introspector`, `migration-planner`, `deploy-executor`, `integrity-tests`, `dialect-core`, `manifest-types` |
| entry | `dmt-init` | `init` verb: project scaffold. | — |
| entry | `dmt-cli` | The `dmt` command: routes verbs to task `main`s by path. | — |

## Rules

- A component reaches a dependency only through the glossary's
  "Dependency loading", passing along the `repo_root` its own caller gave
  it. Every library function that loads a dependency takes a keyword
  `repo_root` defaulting to the current working directory.
- Only `connectors` and the task components perform warehouse I/O.
  Dialects are pure: they return SQL text and parse result rows handed to
  them.
- Only task components and `dmt-cli` read `sys.argv`, write to
  `stdout`, or set an exit code.
- Third-party packages allowed at run time: `PyYAML`, `Jinja2`,
  `jsonschema`, `sqlglot`, `duckdb`; and, imported lazily inside
  `connectors` only, the optional drivers `psycopg` (the `postgres`
  extra, D10), `snowflake-connector-python`,
  `google-cloud-bigquery`, `redshift_connector`, `databricks-sql-connector`,
  `pyodbc`, `oracledb`.

## Change log

- Initial draft.
- `psycopg` is an optional driver, no longer a runtime package (D10).
- The API components, the `export` verb and `constraint-fixtures` are listed (D11).
- `reverse-engineer` asks `model-compiler` what it would refuse (D21).
