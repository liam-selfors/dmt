---
id: comp-dialect-databricks
title: Databricks Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# Databricks Dialect

## Purpose

Renders dmt models as Databricks SQL DDL for Unity Catalog Delta tables (catalogs as databases), declaring primary and foreign keys as informational constraints, enforcing checks natively through Delta CHECK constraints, maps logical types to Databricks types and back, and reads a schema's actual state from the catalog's information_schema.

## Scope

**In scope:** the databricks dialect: capabilities, types, DDL overrides, partitioning, liquid clustering and table properties, introspection queries.

**Out of scope:** connecting (connectors); Hive metastore tables; streaming tables; column masks.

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
- AC-DBX-009: dialect-core is loaded from repo_root's gen, once (R-DBX-001).
