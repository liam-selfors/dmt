---
id: P-REFERENTIAL-INTEGRITY
title: Referential Integrity Holds on Every Platform
status: draft
owners: [dmt-core]
---

# Referential Integrity Holds on Every Platform

## Purpose

Every declared key and relationship is upheld: natively where the
platform enforces it, and by generated integrity tests wherever the
platform only records it or cannot declare it, so the guarantee does not
depend on the warehouse.

## Scope

In scope: enforcement-mode resolution, integrity tests, test reporting.
Out of scope: repairing violating data.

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

### CS-RI-001
Covers: P-REFERENTIAL-INTEGRITY
Kind: generated-test

```gherkin
Given an applied duckdb project where orders references customer (on
  duckdb a foreign key resolves to enforcement "test" by default, so no
  enforcement setting is written anywhere), and a row in orders whose customer_id has no
  customer row
When "dmt test" runs
Then it exits 1 and the failing test names the foreign key and reports 1
  violating row
```

### CS-RI-002
Covers: P-REFERENTIAL-INTEGRITY
Kind: generated-test

```gherkin
Given the same project applied to a postgres target
When a row with an unknown customer_id is inserted into orders
Then postgres rejects the insert with a foreign key violation
```
