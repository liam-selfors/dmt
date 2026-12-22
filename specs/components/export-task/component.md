---
id: comp-export-task
title: Export Task
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task, comp-model-schema, comp-dialect-registry, comp-fastapi-exporter]
realizes: [P-API-FROM-MODEL]
sealed: false
---

# Export Task

## Purpose

Implements `dmt export fastapi`: it compiles the project, writes the
generated API package to a directory, and with `--check` reports instead
whether the files there are what dmt would write, so that a build fails
when the model and the app have drifted apart.

## Scope

**In scope:** the verb, its flags, output and exit codes, which files it may replace or remove.

**Out of scope:** the content of the files (`fastapi-exporter`).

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

- Initial draft (D11, #32).
