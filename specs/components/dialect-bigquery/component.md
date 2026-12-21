---
id: comp-dialect-bigquery
title: BigQuery Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# BigQuery Dialect

## Purpose

Renders dmt models as BigQuery DDL (datasets as schemas, projects as databases), declaring primary and foreign keys as NOT ENFORCED constraints and leaving unique keys and checks to integrity tests because BigQuery has neither, carries descriptions as table and column OPTIONS, and reads a dataset's tables, columns and keys from INFORMATION_SCHEMA.

## Scope

**In scope:** the bigquery dialect: capabilities, types, DDL overrides, partitioning and clustering options, IAM-role grants, introspection queries.

**Out of scope:** connecting (connectors); views, materialized views, row-level security.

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
- The exact capabilities list includes `not_valid`, false here (AC-BQ-010, liam-selfors/dmt#7).
