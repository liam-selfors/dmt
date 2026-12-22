---
id: comp-api-compiler
title: API Compiler
status: draft
owners: [dmt-core]
depends_on: [comp-api-types, comp-model-schema, comp-manifest-types, comp-type-system]
realizes: [P-API-FROM-MODEL]
sealed: false
---

# API Compiler

## Purpose

Turns the `api` section of a model file into a compiled API: every
reference, column, type and default resolved against the project's
compiled entities, table resources spelled out as routes. It reports each
mistake it can find with a code and the place in the file, so a route
that could never work is found by `dmt compile` and not by a request.

## Scope

**In scope:** references, columns, paths, access, shapes, route order, what is not built yet.

**Out of scope:** the structure of the section (`model-schema`), line numbers and diagnostics (`model-compiler`), importing handlers, generating code.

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

- Initial draft (D11, #32).
