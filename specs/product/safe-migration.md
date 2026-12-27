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

- `dmt_project.yml`: `name: shop`, `config-version: 1`, and optionally
  `defaults: {constraint_validation: deferred}`, which on postgres adds a
  check or foreign key to an existing table without checking its existing
  rows and checks them after the rest of the apply has committed.
- `profiles.yml`: profile `shop` with `target: dev` and the output
  `dev: {type: duckdb, path: <absolute project dir>/dev.duckdb, schema: main}`.
  An offline plan for another adapter needs only an output
  `{type: <adapter>, schema: main}`. A postgres output is
  `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>, schema: <a fresh
  schema name>}`; a scenario that needs it is skipped when that
  environment variable is unset, and drops its schema afterwards. An
  output may also set `lock_timeout` (seconds): on postgres, a statement
  that waits longer than that for a lock fails.
- `models/<name>.yml`: a mapping whose first key is `version: 1` and
  whose `entities` is a list. An entity has `name` and optionally
  `schema`, `description` (a string) and `checks` (a list of
  `{expression: "<SQL>"}` mappings, entity-level only, each with an
  optional `name`). Each of its
  `columns` has `name` and `type` (a logical type such as `bigint`,
  `integer`, `string`, `string(320)`, `boolean`, `date`,
  `timestamp_tz` or `"decimal(12,2)"`, quoted in flow style because of
  the comma) and optionally `primary_key: true`, `nullable: false`,
  `unique: true`, `default`, `description`, `accepted_values: [...]` and
  `references: "ref('<entity>')"`, which declares a single-column
  foreign key to that entity's primary key. An entity may also have
  `indexes` (a list of `{name: <index name>, columns: [<column>, ...]}`
  mappings, whose `name` is optional) and `unique_keys` (a list of
  `{name: <key name>, columns: [<column>, ...]}` mappings). A model file may also have
  `domains`, a list of `{name: <domain>, type: <type>, checks:
  ["{column} >= 0", ...]}` mappings, where the token `{column}` stands
  for the column; a column then has `domain: <domain>` in place of
  `type`.
  No other keys are valid.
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

### CS-SAFE-003
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  entity "time_entry" (columns id bigint primary key, hours integer) and
  the entity check "hours > 0 and hours <= 24"
When "dmt apply" runs, then "dmt plan --detailed-exitcode", then the
  check is changed to "hours > 0 and hours <= 20" and
  "dmt plan --detailed-exitcode" runs again
Then the apply exits 0 and its output contains "Converged"; the first
  plan exits 0; the second exits 2, and some line of its output that
  begins with "-- [" contains "20" and some such line (the same one or
  another) contains "24", so the reader sees the new check and the old one (the catalog may show the old expression
  with quotes and parentheses, such as ("hours" <= 24)); and no line of that output that starts with "-- [" appears
  twice
```

### CS-SAFE-004
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given that time_entry project applied to a postgres target, a row
  (1, 22) inserted into time_entry, and the check then changed to
  "hours > 0 and hours <= 20"
When "dmt plan --preflight" runs, then "dmt apply --preflight"
Then the plan exits 1 and its output contains "1 existing row violates";
  the apply exits 2 and applies nothing, so inserting the row (2, 23)
  into time_entry still succeeds
```

### CS-SAFE-005
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given that time_entry project applied to a postgres target whose output
  sets lock_timeout: 1, and a second database session that has run
  "BEGIN" and then a SELECT from time_entry and keeps its transaction
  open
When a nullable column "note" (string) is added to time_entry and
  "dmt apply" runs
Then it exits 1 within 30 seconds and its output contains "lock timeout";
  after the second session rolls back, "dmt apply" exits 0
```

### CS-SAFE-006
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  entity "orders" (columns id bigint primary key, amount integer,
  customer_id bigint) and the index ix_amt on [amount]
When "dmt apply" runs, then ix_amt is changed to [amount, customer_id]
  and "dmt apply" runs again, then "dmt plan --detailed-exitcode"
Then both applies exit 0, the plan exits 0, and the target's catalog
  shows ix_amt on orders over the columns amount and customer_id, in
  that order (issue #14: the old ix_amt is dropped before the new one is
  created)
```

### CS-SAFE-007
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given a postgres target and a project whose dmt_project.yml sets
  defaults constraint_validation: deferred, with entities "customer"
  (id bigint primary key) and "orders" (id bigint primary key,
  customer_id bigint), applied; then a row (1) inserted into customer
  and a row (1, 99) into orders, and orders.customer_id given
  references: "ref('customer')"
When "dmt plan" runs, then "dmt apply", then inserting the orders row
  (2, 98) is tried, then "dmt plan --detailed-exitcode" runs, then the
  orders row (1, 99) is deleted and "dmt apply" runs again
Then the plan's output contains "NOT VALID" and "VALIDATE CONSTRAINT";
  the first apply exits 1 and its output contains "Apply partly
  complete"; the insert of (2, 98) fails with a foreign key violation,
  because the constraint is in place; the plan exits 2 and its output
  contains "VALIDATE CONSTRAINT"; and the second apply exits 0 and its
  output contains "Converged"
```

### CS-SAFE-008
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given a duckdb target and a project with entity "ticket" (columns id
  bigint primary key, and kind string with accepted_values [bug, task]),
  applied, and the rows (1, 'bug') and (2, 'task') inserted into ticket
When kind's accepted_values become [bug, task, idea] and "dmt apply"
  runs without --allow-destructive, then they become [bug, idea] and
  "dmt apply" runs again without --allow-destructive
Then the first of these applies exits 0, its output contains
  "Converged", both rows are still there and the row (3, 'idea') can be
  inserted; the second exits 2, its output names the rebuild of ticket,
  and all three rows are still there
```

### CS-SAFE-009
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given a postgres target and a project with entity "stake" (columns id
  bigint primary key, closed_by_side_of_the_user string(4) and
  closed_popularity_of_the_subject bigint), an index without a name on
  [closed_by_side_of_the_user, closed_popularity_of_the_subject], and a
  check named "ck_stake_" followed by 60 letters x, "id > 0"
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", and the plan
  exits 0, though PostgreSQL keeps only the first 63 characters of both
  names (issue #38)
```

### CS-SAFE-010
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  the domain "percent" (integer, with the checks "{column} >= 0"
  and "{column} <= 100") and the entity "score" with columns id bigint primary
  key, n bigint, and share of the domain percent, and the entity checks
  ck_a "n >= 0" and ck_b "n <= 100"
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", the plan
  exits 0, and inserting (1, 101, 5), (1, -1, 5), (1, 5, 101) or
  (1, 5, -1) into score fails (issue #41: DuckDB gives both checks on a
  column one name)
```

### CS-SAFE-011
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  the entity "score" (columns id bigint primary key, n bigint) and the
  entity checks ck_a "n >= 0" and ck_b "n <= 100", applied, and the row
  (1, 5) inserted into score
When the check ck_c "n <> 7" is added and "dmt apply
  --allow-destructive" runs, then "dmt plan --detailed-exitcode"; then
  ck_b is removed and "dmt apply --allow-destructive" and "dmt plan
  --detailed-exitcode" run again
Then both applies exit 0 with "Converged" in their output and both plans
  exit 0; after the first, inserting (2, 101) and (2, 7) fails; after the
  second, (2, 7) and (2, -1) fail and (2, 101) can be inserted; and the
  row (1, 5) is still there
```

### CS-SAFE-012
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  the entity "pair" (columns id bigint primary key, a_b integer, c
  integer, a integer and b_c integer) and the unique_keys uq_one on
  [a_b, c] and uq_two on [a, b_c], which DuckDB gives one name
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", and the plan
  exits 0
```

### CS-SAFE-013
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  the entity "item" (columns id bigint primary key, and name string),
  applied, and the row (1, 'a') inserted into item
When the nullable string column "note" with the description "A note" is
  added and "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", the plan
  exits 0, and the comment of item.note in the database is "A note"
  (issue #42)
```

### CS-SAFE-014
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, a project with
  the entity "item" (columns id bigint primary key, and name string),
  applied, and the row (1, 'a') inserted into item
When the integer column "qty" with nullable: false and no default is
  added, and "dmt plan" and "dmt apply" run
Then the plan exits 2 and the apply exits 2, both with "error E501",
  "Cannot add" and "item.qty" on stderr, target/plan.json has one refusal
  with code "E501" and column "qty", and item has no column qty; and with the default
  "0" on qty, "dmt apply" exits 0 with "Converged" in its output and the
  row's qty is 0 (issue #42)
```

### CS-SAFE-015
Covers: P-SAFE-MIGRATION
Kind: generated-test

```gherkin
Given a database of the scenario's own on the DMT_TEST_POSTGRES_DSN
  server (a fresh name, created by the scenario and dropped at the end
  even when it fails; skipped when the variable is unset or the role
  can't create databases) in which the scenario has run
  CREATE SCHEMA "Sales" and CREATE SCHEMA "My Sales", and a postgres
  target (`{type: postgres, dsn: <the DSN of that database>, schema:
  Sales}`) with the entity customer (id bigint primary key)
When "dmt plan" and then "dmt apply" run, then "dmt plan --detailed-exitcode"
Then the plan has a "create schema" step, the apply exits 0 with
  "Converged" in its output, the database then has a schema sales
  holding the tables customer and dmt_audit, the schema "Sales" is still
  empty, and the plan exits 0 (D19)
When the target's schema is "My Sales" and the same three commands run
Then the plan has no "create schema" step, the apply exits 0 with
  "Converged" in its output, the schema "My Sales" holds customer and
  dmt_audit, and the plan exits 0
```
