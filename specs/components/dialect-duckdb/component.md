---
id: comp-dialect-duckdb
title: DuckDB Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# DuckDB Dialect

## Purpose

Renders dmt models as DuckDB DDL for local development and CI, maps logical types to DuckDB types and back, emulates identity columns with sequences, and reads a DuckDB database's actual tables, columns, keys, checks, indexes and comments from DuckDB's catalog functions.

## Scope

**In scope:** the duckdb dialect: capabilities, types, sequence-backed identity, DDL overrides, catalog introspection, default normalization.

**Out of scope:** connecting (connectors); MotherDuck-specific features.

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
- `constraint_id` in the key and foreign key rows, so that constraints DuckDB gives one name stay apart (R-DUCK-006, AC-DUCK-011, liam-selfors/dmt#41).
- `add_column` adds a nullable identity column through its sequence, and leaves a required one to a rebuild (R-DUCK-011, AC-DUCK-012, liam-selfors/dmt#48).
- Identity sequences survive a rebuild under the table's name and go with their column (R-DUCK-012, AC-DUCK-013, liam-selfors/dmt#58).
- A rebuild keeps the native foreign keys the model keeps, and refuses a native self-reference it could not keep (R-DUCK-013, AC-DUCK-014, D15, liam-selfors/dmt#65).
- Introspection reads enum labels, generated columns, the columns of a check, and views, and an identity column has an integer type (D21, R-DUCK-005, R-DUCK-014, AC-DUCK-015, #80).
