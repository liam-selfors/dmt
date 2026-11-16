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
