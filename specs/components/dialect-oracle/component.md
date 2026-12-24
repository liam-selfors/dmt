---
id: comp-dialect-oracle
title: Oracle Dialect
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY, P-SAFE-MIGRATION]
sealed: false
---

# Oracle Dialect

## Purpose

Renders dmt models as Oracle Database DDL with every constraint natively enforced, maps logical types to Oracle types (character semantics, NUMBER, CLOB, BLOB) and back, and reads a schema's tables, columns, constraints, indexes and comments from the ALL_ data dictionary views.

## Scope

**In scope:** the oracle dialect: capabilities, types, DDL overrides, physical options, data-dictionary introspection.

**Out of scope:** connecting (connectors); creating users (schemas must already exist); partitioning; Autonomous Database specifics.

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
- A raw SQL default is rendered as given (D16, dialect-core R-DCORE-012, R-ORA-008, AC-ORA-010).
- `fold_identifier` upper-cases (R-ORA-009, AC-ORA-011, #81).
- AC-ORA-012: dialect-core is loaded from repo_root's gen, once (R-ORA-001).
