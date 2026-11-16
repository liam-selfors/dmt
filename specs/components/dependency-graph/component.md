---
id: comp-dependency-graph
title: Dependency Graph
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types]
realizes: [P-SAFE-MIGRATION, P-MODEL-AS-CODE]
sealed: false
---

# Dependency Graph

## Purpose

Treats a manifest as a graph in which each node depends on the nodes its foreign keys reference, and answers the graph questions deployment and selection need: a parents-first deploy order that tolerates foreign key cycles, which foreign keys close a cycle, and the neighbourhood of a set of nodes within a number of hops.

## Scope

**In scope:** parents and children, deploy order, cycle detection, bounded neighbourhoods.

**Out of scope:** rendering SQL, choosing which constraints to defer (migration-planner decides using this component's answers).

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
