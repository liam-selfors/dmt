---
id: comp-erd-layout
title: ERD Layout
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph]
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# ERD Layout

## Purpose

Computes a deterministic, readable layered layout for an ERD graph (referenced tables in the first layer, referencing tables in later ones, crossings reduced by barycentre ordering, separate components stacked) and orthogonal edge routes, so every diagram of the same model looks the same and large models stay legible.

## Scope

**In scope:** node sizes per column mode, layering with cycle tolerance, crossing reduction, component packing, edge routes, bounds.

**Out of scope:** drawing; interactive repositioning.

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
- `width` and `height` cover the routes as well as the nodes, so a self-edge or a cycle in the last layer is not cut off, and an edge that skips a layer passes between its nodes instead of through them (R-LAY-005, R-LAY-006, AC-LAY-010, AC-LAY-011, AC-LAY-012, liam-selfors/dmt#39).
