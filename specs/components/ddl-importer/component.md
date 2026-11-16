---
id: comp-ddl-importer
title: DDL Importer
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-dialect-registry]
realizes: [P-REVERSE-ENGINEER]
sealed: false
---

# DDL Importer

## Purpose

Parses a file of CREATE TABLE, ALTER TABLE ... ADD CONSTRAINT, CREATE INDEX and COMMENT ON statements in a given dialect into a catalog, so an existing schema kept as DDL scripts can be adopted with reverse-engineer.

## Scope

**In scope:** parsing DDL with sqlglot, mapping physical to logical types through the dialect, constraints declared inline or by ALTER, indexes, comments, warnings for unsupported statements.

**Out of scope:** views, procedures, data statements.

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
