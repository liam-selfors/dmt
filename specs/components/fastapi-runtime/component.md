---
id: comp-fastapi-runtime
title: FastAPI Runtime
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-API-FROM-MODEL]
sealed: false
---

# FastAPI Runtime

## Purpose

Provides the text of `runtime.py`, the module every generated API package
carries: it runs one request in one database transaction, with its lock,
retries, user, guard and path rows, checks the answer, and turns
refusals and database errors into HTTP answers. The text is the same for
every project; the generated routes only call it.

## Scope

**In scope:** the module text and how it behaves on PostgreSQL and DuckDB.

**Out of scope:** the models, tables and routes of a project (`fastapi-models`, `fastapi-routes`), sign-in.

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
- A client that disconnects during a chunked body ends the request without calling the app (R-FRT-013, AC-FRT-013, liam-selfors/dmt#54).
