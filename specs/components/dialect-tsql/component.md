---
id: comp-dialect-tsql
title: T-SQL Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# T-SQL Dialect

## Purpose

Renders dmt models as T-SQL DDL in three variants: SQL Server and Azure SQL with every constraint natively enforced, Azure Synapse dedicated SQL pools with NOT ENFORCED keys and test-only foreign keys, and Microsoft Fabric Warehouse with NOT ENFORCED keys added after table creation; maps logical types per variant and reads a schema's state from the sys catalog views.

## Scope

**In scope:** the tsql dialect and its sqlserver, synapse and fabric variants: capabilities, types, DDL overrides, named default constraints, extended-property comments, distribution options, sys-view introspection.

**Out of scope:** connecting (connectors); Synapse serverless pools; Fabric lakehouse SQL endpoints.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

See `interface/data/`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft.
- A raw SQL default is rendered as given (D16, dialect-core R-DCORE-012, R-TSQL-009, AC-TSQL-015).
