---
id: comp-fastapi-routes
title: FastAPI Routes
status: draft
owners: [dmt-core]
depends_on: [comp-api-types, comp-manifest-types, comp-fastapi-models, comp-fastapi-runtime]
realizes: [P-API-FROM-MODEL]
sealed: false
---

# FastAPI Routes

## Purpose

Writes three files of a generated API package: `resources.py`, the
queries of the table routes; `routes.py`, one typed FastAPI function for
each endpoint, which hands the request to the runtime; and `app.py` with
`create_app`, the only function an application has to call.

## Scope

**In scope:** the text of the three files.

**Out of scope:** what happens inside a request (`fastapi-runtime`), the classes and tables (`fastapi-models`).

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
