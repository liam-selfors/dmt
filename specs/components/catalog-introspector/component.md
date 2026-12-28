---
id: comp-catalog-introspector
title: Catalog Introspector
status: draft
owners: [dmt-core]
depends_on: [comp-connectors, comp-dialect-core, comp-manifest-types]
realizes: [P-SAFE-MIGRATION, P-REVERSE-ENGINEER]
sealed: false
---

# Catalog Introspector

## Purpose

Reads the actual state of a target: runs the dialect's introspection queries for the schemas a model uses over an open connection and builds the catalog the diff, the docs site and reverse engineering compare against.

## Scope

**In scope:** choosing schemas, running introspection queries, building and saving the catalog.

**Out of scope:** the queries themselves (each dialect); connecting (connectors).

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
- With no schemas nothing is queried and the catalog is empty (R-INTRO-004, AC-INTRO-005, liam-selfors/dmt#89).
