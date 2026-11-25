---
id: comp-docs-task
title: Docs Task
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task, comp-model-schema, comp-connectors, comp-catalog-introspector, comp-docs-site, comp-docs-server, comp-erd-graph, comp-erd-exporters, comp-dbt-importer, comp-selector-engine, comp-migration-planner]
realizes: [P-ERD-EXPLORATION, P-DBT-INTEROP]
sealed: false
---

# Docs Task

## Purpose

Implements the dmt verbs that document the model: generating the interactive docs site (optionally with the pending plan, dbt lineage and a catalog snapshot), serving it locally, and exporting the ERD, or a selected part of it, to diagram formats.

## Scope

**In scope:** the docs and erd verbs, their flags, outputs and exit codes.

**Out of scope:** the site, server and exporters themselves.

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
