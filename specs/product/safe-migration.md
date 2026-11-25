---
id: P-SAFE-MIGRATION
title: Changes Deploy as Safe, Reviewable Migrations
status: draft
owners: [dmt-core]
---

# Changes Deploy as Safe, Reviewable Migrations

## Purpose

Deploying compares the desired model with the warehouse's actual state
and applies only the difference, as a plan a human can read first.
Additive changes apply freely; anything that can lose data is refused
unless explicitly allowed; every apply is locked, audited and reported.

## Scope

In scope: introspection, diff, plan, apply, locking, audit, run results.
Out of scope: data backfills and transformation of existing rows beyond
what a type change or table rebuild needs.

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

### CS-SAFE-001
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given a project with entities "customer" and "orders" and a duckdb
  target pointing at an empty database file
When "dmt apply" runs, then "dmt plan" runs again
Then the apply exits 0 and creates both tables, and the second plan
  contains no steps
```

### CS-SAFE-002
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given that applied project, after the column customer.email is deleted
  from the model file
When "dmt apply" runs without --allow-destructive
Then it exits 2, the warehouse still has customer.email, and the output
  names the destructive step; and when it runs with --allow-destructive,
  it exits 0 and the column is gone
```
