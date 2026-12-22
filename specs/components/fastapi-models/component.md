---
id: comp-fastapi-models
title: FastAPI Models
status: draft
owners: [dmt-core]
depends_on: [comp-api-types, comp-manifest-types, comp-type-system, comp-dialect-core]
realizes: [P-API-FROM-MODEL]
sealed: false
---

# FastAPI Models

## Purpose

Writes two files of a generated API package: `models.py`, the Pydantic
classes and types that check requests and answers, and `tables.py`, the
SQLAlchemy tables that match the DDL dmt deploys for the target. With
both made from one manifest, a column's type is stated once.

## Scope

**In scope:** the text of the two files, the names used in them.

**Out of scope:** routes and queries (`fastapi-routes`), creating tables (`dmt apply`).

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
