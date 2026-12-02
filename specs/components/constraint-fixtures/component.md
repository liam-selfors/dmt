---
id: comp-constraint-fixtures
title: Constraint Fixtures
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-dialect-core, comp-integrity-tests]
realizes: [P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Constraint Fixtures

## Purpose

Proves, per target, that bad rows cannot get in unnoticed: a project's fixture files name rows that should be rejected by the database, caught by an integrity test, or accepted, and this component inserts each fixture's rows inside a transaction that is always rolled back, then reports whether the database rejected them, an integrity test caught them, or nothing did.

## Scope

**In scope:** discovering, parsing and validating fixture files; resolving entities and columns against the manifest; running fixtures in a rolled-back transaction; classifying each outcome against its expectation.

**Out of scope:** the CLI (deploy-task's `dmt test --fixtures`); building or running integrity test queries (integrity-tests); keeping any inserted data.

## Definitions

- **Fixture** — one named entry of a fixture file: rows to insert into one or more entities, the fixtures to insert first (`setup`), and the expected outcome.
- **Outcome** — what happened to a fixture's rows: `rejected` (an insert raised), `caught` (all inserts succeeded and at least one integrity test reports more violating rows than before them), or `accepted` (neither).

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

- Initial draft (liam-selfors/dmt#5).
