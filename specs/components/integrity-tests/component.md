---
id: comp-integrity-tests
title: Integrity Tests
status: draft
owners: [dmt-core]
depends_on: [comp-dialect-core, comp-manifest-types]
realizes: [P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Integrity Tests

## Purpose

Builds one integrity test per constraint the target does not enforce natively (and optionally per natively enforced one), runs each as a count of violating rows over an open connection, and reports pass, fail or error with a sample of the offending rows, so referential integrity holds even where the warehouse only records constraints.

## Scope

**In scope:** selecting constraints to test, test naming, running counts and samples, results.

**Out of scope:** writing run_results.json (deploy-task); repairing data.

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
- AC-ITEST-004 gives each summary and status case on its own, and AC-ITEST-005 checks that `select` limits the tests built (R-ITEST-001, R-ITEST-004); no behavior change.
