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
  then "dmt plan" runs against the same database, both through `dmt-cli`'s
  `main`, which routes each verb to the task that owns it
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

### CS-REV-003
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a schema
  holding the table item (id bigint primary key, and note varchar with
  the default '{{x}}' and the check note <> '{%'), with the table comment
  "Total {{ 7 * 7 }}" and the column comment "a {# b #}" on id
When "dmt import warehouse --schema <schema> --out models/imported"
  runs, then "dmt plan --detailed-exitcode" against the same database
Then the import exits 0, the plan exits 0, and the compiled manifest has
  the table description "Total {{ 7 * 7 }}" and the column description
  "a {# b #}" exactly, so the text deploys back to what the database held
```

### CS-REV-004
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given a file holding CREATE TABLE item (id BIGINT PRIMARY KEY, note
  VARCHAR DEFAULT '{{x}}') followed by COMMENT ON TABLE item IS
  'Total {{ 7 * 7 }}'
When "dmt import ddl --dialect postgres <file> --out models/imported"
  runs, then "dmt compile"
Then both exit 0, and the compiled manifest has the description
  "Total {{ 7 * 7 }}" and the default "'{{x}}'" exactly
```

### CS-REV-005
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target (a postgres
  output is `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>, schema: <a
  fresh schema>}`), a project whose model declares subject (id bigint
  primary key), owner (id bigint primary key) and stake (id bigint
  identity primary key, sid bigint, oid bigint, q integer; a unique key
  on sid and oid; the check q >= 0; the index ix_q on q; native foreign
  keys on sid to subject and on oid to owner), applied with "dmt apply"
  so that the schema also holds dmt's own dmt_audit and dmt_deploy_lock
When a second project with the same profile runs "dmt import warehouse
  --schema <schema> --out models", then "dmt plan --detailed-exitcode"
Then the import exits 0 and writes exactly subject.yml, owner.yml and
  stake.yml, stake.yml names its index ix_q, and the plan exits 0 with
  no changes (liam-selfors/dmt#73)
```

### CS-REV-006
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given a postgres target (`{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>,
  schema: <a fresh schema>}`) with the project's default quoting (off),
  and in that schema a table created by hand as "Customer" with columns
  id bigint primary key and "Email" text
When "dmt import warehouse --schema <schema> --out models" runs, a column
  phone (string) is added to the imported Customer entity, a new entity
  Order_Line (id bigint primary key, customer_id bigint with a native
  foreign key to Customer's id) is added, and "dmt apply" runs
Then the import exits 0, the apply exits 0 with "Converged: a fresh plan
  has no changes.", the table "Customer" has columns id, Email and
  phone, a table order_line exists, "dmt plan --detailed-exitcode"
  exits 0, and "dmt test" exits 0 (liam-selfors/dmt#81)
```

### CS-REV-007
Covers: P-REVERSE-ENGINEER
Kind: generated-test

```gherkin
Given a postgres target (`{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>,
  schema: <a fresh schema>}`) with quoting off, and in that schema
  tables created by hand as "Orders" and orders (each id bigint primary
  key) and customer (id bigint primary key)
When "dmt import warehouse --schema <schema> --out models" runs
Then it exits 0, writes only customer.yml, and its standard error has a
  warning naming both "Orders" and orders that contains "differ only in
  case" and "neither was imported"
When "dmt plan --detailed-exitcode" runs
Then it exits 0, and the plan.json it writes under the target path
  lists both tables in "unmanaged"
When an entity orders (id bigint primary key) is added to the model and
  "dmt plan" runs
Then it exits 1, and its output names both "Orders" and orders and says
  they differ only in case (liam-selfors/dmt#81)
```
