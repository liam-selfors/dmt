---
id: comp-erd-viewer-interact
title: ERD Viewer Interaction
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout, comp-erd-viewer-render]
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# ERD Viewer Interaction

## Purpose

Supplies the browser-side exploration half of the interactive ERD as a JavaScript module: ranked search over entities and columns, focus on an entity and its neighbours within a number of hops, the shortest relationship path between two entities, filters by schema, tag, subject area, package and pending change, an entity detail panel, keyboard shortcuts and shareable URL state.

## Scope

**In scope:** the JavaScript source, pure query helpers, the explorer wiring to a viewer and page elements.

**Out of scope:** drawing (erd-viewer-render); the page (docs-site).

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
