---
id: comp-api-types
title: API Types
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-API-FROM-MODEL]
sealed: false
---

# API Types

## Purpose

Defines the data classes of a compiled API: its routes with every
reference, default and type resolved, its shapes, and the plain JSON form
the manifest stores. It is what the API compiler produces and the FastAPI
generators read, so none of them needs the model file's own form.

## Scope

**In scope:** the data classes, their JSON form.

**Out of scope:** resolving a model file (`api-compiler`), generating code.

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
