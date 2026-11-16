---
id: comp-dbt-importer
title: dbt Importer
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-DBT-INTEROP, P-ERD-EXPLORATION]
sealed: false
---

# dbt Importer

## Purpose

Reads a dbt project's target/manifest.json and finds which dbt sources and models build on each table dmt manages, so the ERD and docs can show downstream dbt lineage next to the data model.

## Scope

**In scope:** reading dbt manifest.json (schema v10 and later), sources and models with their relations and dependencies, linking them to dmt relation keys.

**Out of scope:** running dbt; editing dbt files.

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
