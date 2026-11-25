---
id: P-GOVERNANCE
title: Model Standards Are Enforced Automatically
status: draft
owners: [dmt-core]
---

# Model Standards Are Enforced Automatically

## Purpose

An organization's modelling standards (naming, documentation, keys,
classification) are checked automatically by configurable lint rules,
and every dmt run produces machine-readable logs and artifacts that CI
and audit can rely on.

## Scope

In scope: lint rules and their configuration, structured logs, secret
redaction, artifact schemas, exit codes. Out of scope: access-control
administration beyond declared grants.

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

### CS-GOV-001
Covers: P-GOVERNANCE
Kind: generated-test

```gherkin
Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
```

### CS-GOV-002
Covers: P-GOVERNANCE
Kind: generated-test

```gherkin
Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
```
