---
id: comp-dialect-core
title: Dialect Core
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-type-system]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Dialect Core

## Purpose

Defines what a dialect is: the capability matrix a platform declares, how each constraint's enforcement mode is resolved from it, and an ANSI base dialect whose statement renderers, type mapping, introspection queries and integrity-test queries every platform dialect inherits and overrides only where its SQL differs.

## Scope

**In scope:** the Dialect protocol, Capabilities, enforcement resolution, accepted-value checks, the ANSI BaseDialect, SQL literal quoting, catalog row shapes and catalog building.

**Out of scope:** platform specifics (each dialect-*), executing SQL (connectors).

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
- `add_constraint_warning` hook, `None` in the base (issue #11).
