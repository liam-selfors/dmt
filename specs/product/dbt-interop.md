---
id: P-DBT-INTEROP
title: dmt and dbt Work Together
status: draft
owners: [dmt-core]
---

# dmt and dbt Work Together

## Purpose

The model dmt deploys becomes dbt's starting point: dmt exports dbt
sources with tests and model contracts derived from its keys and
constraints, reads dbt's artifacts to show dbt lineage on the ERD, and
shares dbt's profiles file.

## Scope

In scope: dbt YAML export, dbt artifact import, profile sharing. Out of
scope: running dbt.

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

### CS-DBT-001
Covers: P-DBT-INTEROP
Kind: generated-test

```gherkin
Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
```

### CS-DBT-002
Covers: P-DBT-INTEROP
Kind: generated-test

```gherkin
Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
```

### CS-DBT-003
Covers: P-DBT-INTEROP
Kind: generated-test

```gherkin
Given a compiled project whose entity customer has the description
  "Total {% raw %}{{ 7 * 7 }}{% endraw %}" in its model file
When "dmt dbt export --out <dir>" runs
Then the customer table's description in <dir>'s sources YAML, rendered
  with Jinja, is "Total {{ 7 * 7 }}"
```
