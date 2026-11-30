---
id: P-ERD-EXPLORATION
title: The Model Can Be Explored as an Interactive ERD
status: draft
owners: [dmt-core]
drivers: [browser]
---

# The Model Can Be Explored as an Interactive ERD

## Purpose

Anyone can open a browsable documentation site of the model, centred on
an interactive entity-relationship diagram that scales to hundreds of
entities through search, focus, filtering and subject-area grouping, and
that can overlay a pending plan's changes; the diagram also exports to
common diagram formats.

## Scope

In scope: ERD graph, layout, the static docs site and its viewer, the
local server, diagram exports. Out of scope: editing the model from the
UI.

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

### CS-ERD-001
Covers: P-ERD-EXPLORATION
Kind: generated-test

```gherkin
Given a compiled project with three entities and two foreign keys
When "dmt docs generate" runs
Then target/docs/index.html exists, and the graph data it embeds has 3
  nodes, 2 edges, and a position for every node
```

### CS-ERD-002
Covers: P-ERD-EXPLORATION
Kind: generated-test

```gherkin
Given the same project
When "dmt erd export --format mermaid" runs
Then the output is an erDiagram with one block per entity and one
  relationship line per foreign key
```

### CS-ERD-003
Covers: P-ERD-EXPLORATION
Kind: generated-test

```gherkin
Given a project whose model declares entities customer (primary key id)
  and orders (primary key id, customer_id references ref('customer'))
When "dmt docs generate" runs, and the browser fixture opens
  target/docs/index.html at 1280 by 800 with no network
Then the page shows 2 elements matching css=#dmt-erd .dmt-node and 1
  matching css=#dmt-erd .dmt-edge, with no console error and no blocked
  request
And filling "orders" into css=#dmt-search makes the first css=.dmt-result
  read "orders"; clicking that first result puts "orders" in
  css=#dmt-detail h2
And clicking role=button name="Export SVG" downloads erd.svg
```
