---
id: comp-compile-task
title: Compile Task
status: draft
owners: [dmt-core]
depends_on: [comp-project-config, comp-model-file-loader, comp-model-schema, comp-model-compiler, comp-selector-engine, comp-state-compare, comp-model-linter, comp-constraint-fixtures, comp-package-manager, comp-manifest-types, comp-dialect-registry, comp-dialect-core, comp-dmt-logging]
realizes: [P-MODEL-AS-CODE, P-GOVERNANCE]
uses_var: [VAR-DMT-LOG-FORMAT]
sealed: false
---

# Compile Task

## Purpose

Implements the dmt verbs that work on the model alone (parse, compile, ls, lint, deps, clean, schema) and the shared setup every other task reuses: parsing the common flags, configuring logging, loading the project and target, and compiling the project for the target including the target dialect's physical-option and strict-enforcement checks.

## Scope

**In scope:** common flags, context building, compile for a target, the seven verbs, their output and exit codes, writing manifest.json.

**Out of scope:** warehouse access (deploy-task); docs (docs-task).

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
- `dmt lint` loads the project's constraint fixtures and passes them to `lint`, for the `require-fixture` rule; a fixture file error returns 3 (R-CTASK-008, AC-CTASK-011, liam-selfors/dmt#5).
- `dmt ls` and `dmt lint` print the diagnostics of a project that does not compile to stderr, so their stdout holds only their result, and `dmt clean` reports only directories that existed: what the committed code did and no criterion checked (R-CTASK-002, R-CTASK-007, R-CTASK-008, R-CTASK-009, AC-CTASK-012).
- Two names that the platform would cut to the same name are refused (E303, R-CTASK-011, AC-CTASK-013, liam-selfors/dmt#38).
- Singular nouns in the compile summary when a count is 1 (R-CTASK-006, AC-CTASK-006).
