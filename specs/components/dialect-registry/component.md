---
id: comp-dialect-registry
title: Dialect Registry
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-postgres, comp-dialect-duckdb, comp-dialect-snowflake, comp-dialect-bigquery, comp-dialect-redshift, comp-dialect-databricks, comp-dialect-tsql, comp-dialect-oracle]
realizes: [P-MULTI-PLATFORM-DDL]
sealed: false
---

# Dialect Registry

## Purpose

Maps every supported adapter type to its dialect, so the rest of dmt obtains the right SQL renderer for a target without knowing which component implements it.

## Scope

**In scope:** the adapter type to dialect mapping, lazy loading of the dialect component.

**Out of scope:** dialect behaviour itself.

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
