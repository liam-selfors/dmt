---
id: comp-selector-engine
title: Selector Engine
status: draft
owners: [dmt-core]
depends_on: [comp-dependency-graph, comp-state-compare, comp-manifest-types]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Selector Engine

## Purpose

Evaluates dbt-style --select and --exclude expressions against a manifest, so every dmt verb can act on a precise subset of nodes chosen by name, tag, path, package, schema, source, subject area or change state, extended along foreign key relationships with graph operators.

## Scope

**In scope:** the selector grammar, methods, graph operators, union, intersection, exclusion.

**Out of scope:** YAML selector files; deciding which verbs accept selectors.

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
