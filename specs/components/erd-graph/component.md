---
id: comp-erd-graph
title: ERD Graph
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types]
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# ERD Graph

## Purpose

Builds the entity-relationship graph every diagram and the docs viewer use: one node per entity or source table with its columns and key flags, one edge per foreign key with cardinality, optionality and enforcement mode, optionally overlaid with a pending plan's changes and the dbt models built on each table.

## Scope

**In scope:** graph nodes and edges, key flags, plan and dbt overlays, subject area and schema lists, JSON form.

**Out of scope:** layout (erd-layout); drawing.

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
