---
id: comp-model-file-loader
title: Model File Loader
status: draft
owners: [dmt-core]
depends_on: [comp-project-config]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Model File Loader

## Purpose

Finds every model file of a project and of its installed packages, renders each through Jinja, and parses it as YAML while recording the source line of every value, so later stages can report errors at the exact file and line the user wrote.

## Scope

**In scope:** model file discovery in the root project and installed packages, Jinja rendering, YAML parsing with line positions, duplicate-key detection.

**Out of scope:** validating document structure (model-schema) or meaning (model-compiler); installing packages (package-manager).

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
- `RawDocument.scalar_texts` keeps the source text of numbers and booleans, so a default is used as written (D16, R-LOAD-004, AC-LOAD-007, liam-selfors/dmt#82).
