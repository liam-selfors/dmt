---
id: P-MODEL-AS-CODE
title: The Data Model Is Code
status: draft
owners: [dmt-core]
---

# The Data Model Is Code

## Purpose

A warehouse's tables, columns, keys and constraints are declared in
version-controlled YAML and compiled into one resolved, validated
manifest, the way dbt compiles a project, so every change to the model is
a reviewable diff and every error is caught before anything touches a
warehouse.

## Scope

In scope: project and profile loading, Jinja rendering, model-file
validation, reference resolution, domains, templates, packages, the
manifest artifact, selectors. Out of scope: transformation logic (dbt's
job).

## Capability scenarios

### CS-MAC-001
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given a project whose model files declare an entity "customer" with
  primary key customer_id and an entity "orders" whose customer_id
  column references ref('customer')
When "dmt compile" runs in that project
Then it exits 0 and target/manifest.json contains both entities and a
  foreign key from orders.customer_id to customer.customer_id
```

### CS-MAC-002
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
```

### CS-MAC-003
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target (a postgres
  output is `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>, schema: <a
  fresh schema>}`), a project whose entity item has the columns id
  bigint primary key, qty integer with the unquoted default 0, rate
  decimal(5,2) with the unquoted default 0.10, active boolean with the
  unquoted default false, and token uuid with the default
  {sql: "gen_random_uuid()"} on postgres and {sql: "uuid()"} on duckdb
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and prints "Converged: a fresh plan has no
  changes.", the plan exits 0, and a row inserted with only id gets qty
  0, rate 0.10, active false and a non-null token (liam-selfors/dmt#82)
```

### CS-MAC-004
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given a postgres target (`{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>,
  schema: <a fresh schema>}`) and entity cast_t with id bigint primary
  key, d date with default {sql: "'2020-01-01'::date + 1"}, n integer
  with default {sql: "('1' || '2')::integer"}, and r decimal(10,2) with
  default {sql: "'5'::numeric / 2"}
When "dmt apply" runs (a column's hint being the "write in the model:"
  line printed right after the group line naming that column, whatever
  the hint's text)
Then it exits 1 with "Apply did not converge" and a "write in the
  model:" line for n and for r (PostgreSQL prints both with more casts),
  and none for d
When the whole `default: ...` entry of n and of r in the model file is
  replaced by the text after "write in the model: " on its line (which is
  itself a complete `default: {sql: "..."}` entry), and "dmt plan
  --detailed-exitcode" runs
Then the plan exits 0, and a row inserted with only id has d 2020-01-02,
  n 12 and r 2.50
When r's default is changed to {sql: "'5'::integer / 2"}
Then "dmt plan --detailed-exitcode" exits 2 with a change of r's default,
  "dmt apply" exits 1 printing a "write in the model:" line for r, and a
  new row's r is 2.00
```

### CS-MAC-005
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target (a postgres
  output is `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>, schema: <a
  fresh schema>}`), entity num_t with id bigint primary key and columns
  with these unquoted defaults: a integer 0, b integer -3, c
  decimal(5,2) 1.50, d float64 1e-7, e float64 1E+3, f decimal(38,0)
  99999999999999999999999999999999999999, g decimal(38,10)
  -9999999999999999999999999999.0000000001, and h string with
  default: null
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 with "Converged: a fresh plan has no changes.",
  the plan exits 0, and a row inserted with only id has those values
  and h null
And with c's default written 010 instead, "dmt compile" exits 1 with an
  E215 that says to write 10
```

### CS-MAC-006
Covers: P-MODEL-AS-CODE
Kind: generated-test

```gherkin
Given a database of the scenario's own on the DMT_TEST_POSTGRES_DSN
  server (a fresh name, created by the scenario and dropped at the end
  even when it fails; skipped when the variable is unset or the role
  can't create databases), a postgres target (`{type: postgres, dsn:
  <the DSN of that database>, schema: <a fresh schema>}`), a
  fresh schema name x that needs quotes (mixed case with a space, such as
  "Trgm Ext <suffix>"), a dmt_project.yml with postgres: {extensions:
  [{name: pg_trgm, schema: <x>}]}, and an entity candidate (id bigint
  primary key, label string not null) with the index ix_label on [label]
  with postgres: {method: gin, opclass: [gin_trgm_ops]}
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 with "Converged: a fresh plan has no changes.",
  pg_trgm is installed in schema x, the index uses gin with
  "<x>".gin_trgm_ops, and the plan exits 0
When the index's postgres becomes {method: gist, opclass: [gist_trgm_ops]}
Then "dmt plan" shows the index dropped and created again, classified
  safe, and after "dmt apply" a fresh plan has no changes
And on a duckdb target "dmt plan" prints the warnings that extensions in
  dmt_project.yml are used only on PostgreSQL and that the index's postgres
  options are not used on duckdb, "dmt apply" creates a plain index
  ix_label, and a fresh plan has no changes
```
