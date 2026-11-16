---
id: comp-conformance-task
title: Conformance Task
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task, comp-connectors, comp-catalog-introspector, comp-migration-planner, comp-deploy-executor, comp-integrity-tests, comp-dialect-core, comp-manifest-types]
realizes: [P-SAFE-MIGRATION, P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Conformance Task

## Purpose

Proves dmt works against a real target before a team relies on it: in a fresh scratch schema it deploys a fixed reference model, reads it back, checks that a second plan is empty, checks that integrity is enforced natively or caught by integrity tests as the platform's capabilities say, and removes the schema, reporting every check.

## Scope

**In scope:** the reference model, the scratch schema lifecycle, the checks, the report and exit code.

**Out of scope:** performance benchmarking.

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
