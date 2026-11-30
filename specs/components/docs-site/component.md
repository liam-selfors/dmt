---
id: comp-docs-site
title: Docs Site
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout, comp-erd-viewer-render, comp-erd-viewer-interact, comp-manifest-types]
realizes: [P-ERD-EXPLORATION]
sealed: false
assets: [javascript:static/page.js]
drivers: [browser]
---

# Docs Site

## Purpose

Generates the model's documentation as one self-contained, offline web page: an interactive ERD with search, focus, path finding and filters, a searchable data dictionary of every column, a constraint and enforcement view, and, when a plan is supplied, a view of pending changes overlaid on the diagram.

## Scope

**In scope:** the single-page site, embedded data and layouts, the dictionary, constraints and changes views, the page script that wires views to the viewer.

**Out of scope:** serving the files (docs-server); computing the plan.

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
- The page's own JavaScript moved into the declared asset `static/page.js`, and the page inlines the three viewer assets as ES modules (hotdocs asset kind `javascript`).
