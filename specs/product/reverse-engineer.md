---
id: P-REVERSE-ENGINEER
title: Existing Warehouses Can Be Adopted
status: draft
owners: [dmt-core]
---

# Existing Warehouses Can Be Adopted

## Purpose

An existing schema, read from a live warehouse or from DDL files, becomes
model files that compile back to the same structure, so a team can adopt
dmt without retyping its model.

## Scope

In scope: warehouse import, DDL import. Out of scope: importing other
modelling tools' proprietary formats.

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
  foreign key to that entity's primary key. Scenarios write only these keys. Model files that dmt itself writes, such as those `dmt import` writes, may also use the entity-level forms `primary_key: {columns: [...], name: <name>}` and `foreign_keys: [{name, columns: [...], references: "ref('<entity>')", referenced_columns: [...]}]`, which declare the same keys.
- A command written `dmt <verb> <args>` is run by calling the `main` of
  the realizing component that owns the verb with
  `["<verb>", <args>..., "--project-dir", <dir>, "--profiles-dir", <dir>]`;
  its exit code is the return value, and its output is what it writes to
  stdout and stderr.

## Capability scenarios

### CS-REV-001
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given a duckdb database with tables customer and orders, where orders has
  a foreign key to customer
When "dmt import warehouse --schema main --out models/imported" runs and
  then "dmt plan" runs against the same database
Then the import writes model files that compile, and the plan contains
  no steps
```

### CS-REV-002
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given a file holding CREATE TABLE statements for customer and orders with
  a foreign key
When "dmt import ddl --dialect postgres <file> --out models/imported" runs
Then the written model files declare both entities, and orders declares
  a foreign key on customer_id that references ref('customer'), either
  inline on the column or as an entry of its foreign_keys list
```
