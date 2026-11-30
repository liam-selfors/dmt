---
id: comp-erd-viewer-render
title: ERD Viewer Rendering
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout]
realizes: [P-ERD-EXPLORATION]
sealed: false
assets: [javascript:static/viewer.js]
drivers: [browser]
---

# ERD Viewer Rendering

## Purpose

Supplies the browser-side rendering half of the interactive ERD as the JavaScript asset `static/viewer.js` plus a stylesheet: it draws an ERD graph at its precomputed layout as SVG with crow's-foot relationship markers, subject-area colours and change highlighting, and provides pan, zoom, fit, centring, highlighting, visibility filtering, a minimap and SVG export. Every decision is a pure exported function over JSON; `init(document)` only wires the page to them.

## Scope

**In scope:** the `viewer.js` asset (geometry, markup, the viewer state reducer, `init`), the CSS text, and reading the asset's text for pages that inline it.

**Out of scope:** search, filters and panels (erd-viewer-interact); the page (docs-site); layout (erd-layout).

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
- The JavaScript moved from a Python string into the declared asset `static/viewer.js`, as pure exports plus a decision-free `init(document)`, so it is mutation-tested (hotdocs asset kind `javascript`).
