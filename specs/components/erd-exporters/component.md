---
id: comp-erd-exporters
title: ERD Exporters
status: draft
owners: [dmt-core]
depends_on: [comp-erd-graph, comp-erd-layout]
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# ERD Exporters

## Purpose

Writes an ERD graph in the diagram formats teams already use (Mermaid erDiagram, DBML, PlantUML, Graphviz DOT) and as a standalone static SVG drawn from the deterministic layout with crow's-foot notation, so the model can be embedded in wikis, pull requests and design tools.

## Scope

**In scope:** the five text formats, column modes, escaping, the static SVG renderer.

**Out of scope:** interactive viewing (docs-site); importing these formats.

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
