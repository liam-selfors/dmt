---
id: comp-model-schema
title: Model Schema
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Model Schema

## Purpose

Checks that one parsed model file has the structure the version-1 model file format allows (keys, value types, enumerations, name patterns) and reports every violation with the JSON Pointer of the offending value; it also publishes that structure as a JSON Schema document editors can use for completion.

## Scope

**In scope:** the version-1 JSON Schema, structural validation, the published schema document.

**Out of scope:** meaning that needs other files or types (model-compiler), line numbers (model-file-loader).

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
- R-SCH-001 states that `accepted_values` items are scalars and that a source's `schema` is any string, checked by AC-SCH-005; no behavior change.
- The `api` section (D11, R-SCH-005, R-SCH-006, AC-SCH-006, AC-SCH-007, liam-selfors/dmt#32).
- A column default may be a number, a boolean or `{sql: <text>}`, and the schema's `$id` is under the repository's URL (D16, R-SCH-001, R-SCH-007, AC-SCH-010, liam-selfors/dmt#82).
- `default: null` means no default, a leading-zero number is refused, and numeric literal defaults compare by exact decimal value (D16).
- An index may have `postgres: {method, opclass}` (D18, R-SCH-008, AC-SCH-011, #75).
- A unique key keeps its `enforcement` key (R-SCH-009, AC-SCH-012).
