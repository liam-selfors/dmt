---
id: P-MULTI-PLATFORM-DDL
title: One Model Deploys to Every Major Warehouse
status: draft
owners: [dmt-core]
---

# One Model Deploys to Every Major Warehouse

## Purpose

The same model compiles to correct DDL for Snowflake, BigQuery, Redshift,
Databricks, SQL Server, Azure Synapse, Microsoft Fabric, PostgreSQL,
Oracle and DuckDB, with each platform's types, keys, constraints,
comments, grants and physical options, and with each constraint's
enforcement mode stated explicitly.

## Scope

In scope: type mapping, DDL rendering, the per-dialect capability matrix,
physical options. Out of scope: platform features unrelated to table
structure (warehouses, compute, pipelines).

## Capability scenarios

### CS-MPD-001
Covers: P-MULTI-PLATFORM-DDL
Kind: generated-test

```gherkin
Given a project with entities "customer" and "orders" (orders references
  customer) and a profile with one target for each of the ten adapter types
When "dmt plan --offline --target <t>" runs for each target
Then every run exits 0, every rendered statement parses with sqlglot in
  that target's dialect, and "customer" is created before "orders"
```

### CS-MPD-002
Covers: P-MULTI-PLATFORM-DDL
Kind: generated-test

```gherkin
Given the same project and a "synapse" target
When "dmt plan --offline" runs
Then no statement contains FOREIGN KEY and the plan lists the
  orders-to-customer foreign key with enforcement mode "test"
```
