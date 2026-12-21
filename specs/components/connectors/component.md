---
id: comp-connectors
title: Connectors
status: draft
owners: [dmt-core]
depends_on: [comp-project-config, comp-dmt-logging]
realizes: [P-SAFE-MIGRATION, P-REFERENTIAL-INTEGRITY, P-REVERSE-ENGINEER]
sealed: false
---

# Connectors

## Purpose

Opens a connection to a target's warehouse with the right driver and authentication method and wraps it in one small uniform interface (execute, query with bound parameters, transactions), so the rest of dmt runs SQL on any of the ten adapter types the same way, with drivers imported only when needed and every statement logged without secrets.

## Scope

**In scope:** connection parameters per adapter type, lazy driver import, a uniform Connection, parameter placeholder translation, connect retries, error classification, statement logging.

**Out of scope:** rendering SQL (dialects); pooling; asynchronous queries.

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
- The PostgreSQL driver is an extra; `driver_for("postgres")` is `psycopg[binary]` (D10, #33).
