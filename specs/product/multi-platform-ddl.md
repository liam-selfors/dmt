---
id: P-MULTI-PLATFORM-DDL
title: One Model Deploys to Every Major Warehouse
status: draft
owners: [dmt-core]
---

# One Model Deploys to Every Major Warehouse

## Purpose

The same model compiles to correct DDL for Snowflake, BigQuery, Redshift,
Databricks, SQL Server, Azure Synapse, Microsoft Fabric, PostgreSQL,
Oracle and DuckDB, with each platform's types, keys, constraints,
comments, grants and physical options, and with each constraint's
enforcement mode stated explicitly.

## Scope

In scope: type mapping, DDL rendering, the per-dialect capability matrix,
physical options. Out of scope: platform features unrelated to table
structure (warehouses, compute, pipelines).

## Test project

A scenario's "project" is a fresh temporary directory holding exactly
the files a real dmt user would write; the model-file format is
`comp-model-schema`'s, summarized here because a scenario test sees only
this file, the glossary and the interfaces of the realizing components:

- `dmt_project.yml`: `name: shop`, `config-version: 1`.
- `profiles.yml`: profile `shop` with `target: dev` and the output
  `dev: {type: duckdb, path: <absolute project dir>/dev.duckdb, schema: main}`.
  An offline plan for another adapter needs only an output
  `{type: <adapter>, schema: main}`. A postgres output is
  `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>, schema: <a fresh
  schema name>}`; a scenario that needs it is skipped when that
  environment variable is unset, and drops its schema afterwards.
- `models/<name>.yml`: a mapping whose first key is `version: 1` and
  whose `entities` is a list. An entity has `name` and optionally
  `schema`, `description` (a string) and `checks` (a list of
  `{expression: "<SQL>"}` mappings, entity-level only). Each of its
  `columns` has `name` and `type` (a logical type such as `bigint`,
  `integer`, `string`, `string(320)`, `boolean`, `date`,
  `timestamp_tz` or `"decimal(12,2)"`, quoted in flow style because of
  the comma) and optionally `primary_key: true`, `nullable: false`,
  `unique: true`, `default`, `description`, `accepted_values: [...]` and
  `references: "ref('<entity>')"`, which declares a single-column
  foreign key to that entity's primary key. No other keys are valid.
- A command written `dmt <verb> <args>` is run by calling the `main` of
  the realizing component that owns the verb with
  `["<verb>", <args>..., "--project-dir", <dir>, "--profiles-dir", <dir>]`;
  its exit code is the return value, and its output is what it writes to
  stdout and stderr.

## Capability scenarios

### CS-MPD-001
Covers: P-MULTI-PLATFORM-DDL
Kind: generated-test

```gherkin
Given a project with entities "customer" and "orders" (orders references
  customer) and a profile with one target for each of the ten adapter types
When "dmt plan --offline --target <t>" runs for each target
Then every run exits 0, every rendered statement parses with sqlglot in
  that target's dialect (except synapse and fabric CREATE TABLE statements
  containing NOT ENFORCED, which sqlglot cannot parse; see R-TSQL-008),
  and "customer" is created before "orders"
```

### CS-MPD-002
Covers: P-MULTI-PLATFORM-DDL
Kind: generated-test

```gherkin
Given the same project and a "synapse" target
When "dmt plan --offline" runs
Then no statement contains FOREIGN KEY and the plan lists the
  orders-to-customer foreign key with enforcement mode "test"
```
