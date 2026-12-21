---
id: comp-fastapi-exporter
title: FastAPI Exporter
status: draft
owners: [dmt-core]
depends_on: [comp-api-types, comp-manifest-types, comp-fastapi-models, comp-fastapi-runtime, comp-fastapi-routes, comp-dialect-core]
realizes: [P-API-FROM-MODEL]
sealed: false
---

# FastAPI Exporter

## Purpose

Puts the generated API package together: every file's path and text for
one manifest and target. It is what `dmt export fastapi` writes and what
its check compares with.

## Scope

**In scope:** the set of files, `__init__.py`.

**Out of scope:** writing files (`export-task`), the text of each module.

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
