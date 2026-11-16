---
id: comp-type-system
title: Type System
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-MODEL-AS-CODE, P-SAFE-MIGRATION]
sealed: false
---

# Type System

## Purpose

Defines dmt's platform-neutral logical types: parses type text into a
structured `LogicalType`, renders its one canonical text form, classifies
how a change from one type to another affects existing data, and decides
whether a foreign key column's type is compatible with the column it
references.

## Scope

**In scope:** the logical type language, aliases, canonical text, change
classification, foreign key compatibility.

**Out of scope:** mapping to platform types (each dialect), domains (the
compiler).

## Definitions

- **Family** — the group a type belongs to: `string` (`string`, `char`),
  `integer` (`smallint`, `integer`, `bigint`), `decimal`, `float`
  (`float32`, `float64`), `boolean`, `date`, `time`, `timestamp`,
  `timestamp_tz`, `binary`, `json`, `uuid`, `geography`, `array`,
  `struct`.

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
