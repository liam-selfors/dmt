---
id: comp-erd-viewer-interact
title: ERD Viewer Interaction
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout, comp-erd-viewer-render]
realizes: [P-ERD-EXPLORATION]
sealed: false
assets: [javascript:static/explorer.js]
---

# ERD Viewer Interaction

## Purpose

Supplies the browser-side exploration half of the interactive ERD as the JavaScript asset `static/explorer.js`: ranked search over entities and columns, focus on an entity and its neighbours within a number of hops, the shortest relationship path between two entities, filters by schema, tag, subject area, package and pending change, an entity detail panel, keyboard shortcuts and shareable URL state. Every decision is a pure export: `reduce` turns a page event into a new state and a list of effects, and `init(document)` only applies them.

## Scope

**In scope:** the `explorer.js` asset (query helpers, the explorer reducer and its effects, `init`) and reading the asset's text for pages that inline it.

**Out of scope:** drawing (erd-viewer-render); the page (docs-site).

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

See `interface/data/` and `interface/assets/`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft.
- The JavaScript moved from a Python string into the declared asset `static/explorer.js`: pure helpers, a reducer returning effects, and a decision-free `init(document)`; the viewer is reached through `dmt:viewer`/`dmt:select` events, so it is mutation-tested (hotdocs asset kind `javascript`).
