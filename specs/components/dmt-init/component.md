---
id: comp-dmt-init
title: dmt Init
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# dmt Init

## Purpose

Creates a new dmt project directory with a project file, an example model of two related entities, a profile for local DuckDB development (or a commented template for another adapter), a .gitignore and a README, so a team can compile, plan and apply within a minute.

## Scope

**In scope:** the init verb, the scaffold files, never overwriting.

**Out of scope:** installing drivers; creating warehouse objects.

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
