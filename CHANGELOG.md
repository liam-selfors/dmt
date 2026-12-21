# Changelog

All notable changes to dmt are listed here. dmt follows
[PEP 440](https://peps.python.org/pep-0440/) versions; while it is in
alpha (`0.1.0aN`), any release may change command-line options, the
model file format or `plan.json`, and each such change is called out
below.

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
