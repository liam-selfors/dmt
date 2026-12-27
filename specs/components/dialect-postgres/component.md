---
id: comp-dialect-postgres
title: PostgreSQL Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
uses_var: [VAR-DMT-TEST-POSTGRES-DSN]
sealed: false
---

# PostgreSQL Dialect

## Purpose

Renders dmt models as PostgreSQL DDL with every constraint natively enforced, maps logical types to PostgreSQL types and back, and reads a PostgreSQL schema's actual tables, columns, keys, foreign keys, checks, indexes and comments from pg_catalog so it can be compared with the model.

## Scope

**In scope:** the postgres dialect: capabilities, types, DDL overrides, physical options, pg_catalog introspection, default normalization.

**Out of scope:** connecting (connectors); PostGIS geography; partitioned tables.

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
- `NOT VALID` and `VALIDATE CONSTRAINT` for `constraint_validation: deferred`: `not_valid` capability, `validate_constraint` without a statement timeout, `is_validated` in introspection (R-PG-001, R-PG-007, R-PG-011, AC-PG-001, AC-PG-011, AC-PG-012, liam-selfors/dmt#7).
- The introspection queries sort their rows, as the committed code did and no criterion checked, so `dmt import` writes the same files on every run (R-PG-007, AC-PG-013).
- Criteria for default normalization and the edges of the physical options; only parentheses that enclose a whole default are stripped (R-PG-008, AC-PG-014, AC-PG-015).
- AC-PG-012 names the variable its live server comes from; the test used to look for other names and skip.
- `fold_identifier` lower-cases (R-PG-012, AC-PG-016, #81).
- Index methods and operator classes, `create_extension`, and extension and opclass introspection (D18, R-PG-013, AC-PG-017, #75).
- Index methods and opclass parts are quoted as names, so neither can add a statement (D18, R-PG-013, AC-PG-018).
- Introspection lists every schema, and the extension test uses a database of its own (D19, R-PG-013, AC-PG-017).
- Introspection reads `serial` columns as identity, enum labels, generated columns, the columns of a check, expression and partial indexes, and views; a cast to a schema-qualified type is stripped from a default (D21, R-PG-007, R-PG-008, R-PG-014, AC-PG-019, AC-PG-020, AC-PG-021, AC-PG-022, #80).
- AC-PG-020 says that `views` is a top-level key of the catalog's platform, beside `postgres`; the behaviour is unchanged.
