---
id: comp-erd-viewer-render
title: ERD Viewer Rendering
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout]
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# ERD Viewer Rendering

## Purpose

Supplies the browser-side rendering half of the interactive ERD as a JavaScript module and stylesheet: it draws an ERD graph at its precomputed layout as SVG with crow's-foot relationship markers, subject-area colours and change highlighting, and provides smooth pan, zoom, fit, centring, highlighting, visibility filtering, a minimap and SVG export.

## Scope

**In scope:** the JavaScript source and CSS text, pure geometry and markup helpers, the viewer object API.

**Out of scope:** search, filters and panels (erd-viewer-interact); the page (docs-site); layout (erd-layout).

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
