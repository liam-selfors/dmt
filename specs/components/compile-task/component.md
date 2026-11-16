---
id: comp-compile-task
title: Compile Task
status: draft
owners: [dmt-core]
depends_on: [comp-project-config, comp-model-file-loader, comp-model-schema, comp-model-compiler, comp-selector-engine, comp-state-compare, comp-model-linter, comp-package-manager, comp-manifest-types, comp-dialect-registry, comp-dialect-core, comp-dmt-logging]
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
