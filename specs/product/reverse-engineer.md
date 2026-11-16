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
Then the written model files declare both entities and the foreign key
```
