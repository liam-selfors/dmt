---
id: comp-reverse-engineer
title: Reverse Engineer
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-model-schema, comp-model-compiler]
realizes: [P-REVERSE-ENGINEER]
sealed: false
---

# Reverse Engineer

## Purpose

Turns a catalog (an existing schema read from a warehouse or parsed from DDL) into model files in dmt's format, one file per table, with columns, keys, foreign keys as refs, checks, indexes and comments, so the files compile back to the same structure.

## Scope

**In scope:** catalog to model-file YAML, name case folding, constraint name retention, writing files without clobbering.

**Out of scope:** reading the warehouse (catalog-introspector) or DDL (ddl-importer).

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
- AC-REV-008 checks how unique keys, checks and indexes are written (R-REV-001, R-REV-003); no behavior change.
- Text copied from the catalog is written with template escaping, so it compiles back to exactly what the database held and never runs as template code (R-REV-008, AC-REV-009, D12).
- `to_model_files` can write every foreign key's enforcement, so an import keeps the database's native keys native (R-REV-002, AC-REV-002, D15, liam-selfors/dmt#65).
- dmt's own audit tables are never imported, and index names are kept apart from constraint names (R-REV-001, R-REV-003, AC-REV-001, AC-REV-003, liam-selfors/dmt#73).
- Tables whose names differ only in case are skipped and named (R-REV-009, AC-REV-010, #81).
- Index `postgres` options and installed extensions are imported or listed (D18, R-REV-010, AC-REV-011, #75).
- An enum's labels and dmt's own accepted-value checks are written as `accepted_values`, a default that isn't portable as raw SQL, and what a model can't hold is left out and named by `skipped_objects` (D21, R-REV-001, R-REV-003, R-REV-010, R-REV-011, R-REV-012, R-REV-013, AC-REV-012 to AC-REV-017, #79, #80).
- A string default that contains a quote is written in double quotes, `default: "'new'"`, so it reads as the SQL it is (D21, R-REV-001, AC-REV-018).
- AC-REV-018's raw default holds a single quote, as the double-quoted rule of R-REV-001 needs; the behaviour is unchanged.
