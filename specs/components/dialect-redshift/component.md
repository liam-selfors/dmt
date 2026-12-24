---
id: comp-dialect-redshift
title: Redshift Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# Redshift Dialect

## Purpose

Renders dmt models as Amazon Redshift DDL, declaring primary, unique and foreign keys as Redshift's informational constraints and leaving checks to integrity tests, maps logical types to Redshift types and back, applies distribution and sort keys, and reads a schema's actual state from Redshift's catalog.

## Scope

**In scope:** the redshift dialect: capabilities, types, DDL overrides, distribution and sort options, introspection queries.

**Out of scope:** connecting (connectors); Redshift Spectrum external tables; materialized views.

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
- The exact capabilities list includes `not_valid`, false here (AC-RS-007, liam-selfors/dmt#7).
- `fold_identifier` lower-cases (R-RS-007, AC-RS-010, #81).
