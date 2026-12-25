---
id: comp-dialect-snowflake
title: Snowflake Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# Snowflake Dialect

## Purpose

Renders dmt models as Snowflake DDL, declaring primary, unique and foreign keys as informational (optionally RELY) constraints because Snowflake does not enforce them and CHECK constraints as enforced ones, maps logical types to Snowflake types and back, and reads a Snowflake schema's tables, columns, keys and comments through INFORMATION_SCHEMA and SHOW commands.

## Scope

**In scope:** the snowflake dialect: capabilities, types, DDL overrides, physical options, introspection queries.

**Out of scope:** connecting (connectors); hybrid tables, dynamic tables, masking and row access policies.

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
- Snowflake enforces CHECK constraints: `native` check mode (opt-in; `auto` stays `test` until a live conformance run), `ENABLE NOVALIDATE` when adding a check to an existing table with a plan warning, checks introspected from `CHECK_CONSTRAINTS`, and the `pipe_loaded` physical option (issue #11).
- The exact capabilities list includes `not_valid`, false here (AC-SNOW-009, liam-selfors/dmt#7).
- `fold_identifier` upper-cases (R-SNOW-010, AC-SNOW-015, #81).
