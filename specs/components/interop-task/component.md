---
id: comp-interop-task
title: Interop Task
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task, comp-model-schema, comp-connectors, comp-catalog-introspector, comp-reverse-engineer, comp-ddl-importer, comp-dbt-exporter, comp-dbt-importer, comp-dialect-registry]
realizes: [P-REVERSE-ENGINEER, P-DBT-INTEROP]
sealed: false
---

# Interop Task

## Purpose

Implements the dmt verbs that move models in and out of dmt: importing an existing warehouse schema or DDL files as model files, exporting dbt sources, tests and contracts, and showing which dbt models build on each dmt table.

## Scope

**In scope:** the import and dbt verbs, their flags, defaults, console output and exit codes.

**Out of scope:** the conversions themselves (their components).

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
- `dmt import warehouse` writes `enforcement: native` on foreign keys where the dialect's default isn't native, so a fresh import plans nothing on DuckDB (R-ITASK-002, D15, liam-selfors/dmt#65).
- `import warehouse` warns about tables it skipped because their names differ only in case (R-ITASK-008, #81).
- `import warehouse` notes installed extensions (D18, R-ITASK-009, #75).
- Subcommands carry help text, and the extension import test uses a database of its own (D19, R-ITASK-006, AC-ITASK-011, AC-ITASK-014).
- `import warehouse` prints a line for everything it leaves out (D21, R-ITASK-002, R-ITASK-010, AC-ITASK-015, #80).
