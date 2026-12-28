---
id: comp-deploy-task
title: Deploy Task
status: draft
owners: [dmt-core]
depends_on: [comp-compile-task, comp-model-schema, comp-connectors, comp-catalog-introspector, comp-migration-planner, comp-deploy-executor, comp-integrity-tests, comp-selector-engine, comp-state-compare, comp-dialect-core, comp-manifest-types, comp-constraint-fixtures]
realizes: [P-SAFE-MIGRATION, P-REFERENTIAL-INTEGRITY, P-MULTI-PLATFORM-DDL, P-GOVERNANCE, P-DBT-INTEROP]
sealed: false
---

# Deploy Task

## Purpose

Implements the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock): it checks the configuration and connection, compiles the project, reads the target's catalog and previous applied state, plans and safely applies migrations, runs integrity tests, and writes plan and run-result artifacts with CI-friendly exit codes.

## Scope

**In scope:** the five verbs, offline planning, state directories, saved-plan staleness checks, run_results.json, console output.

**Out of scope:** the individual steps (their components).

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
- `dmt plan` prints the plan warnings (R-DTASK-014), so the Snowflake `ENABLE NOVALIDATE` warning of issue #11 is visible.
- apply prints one line per change with the plan's [i] / [i-j] label and reports `Apply complete: <n> change(s)`, matching the plan summary; the non-convergence message counts changes too; run_results.json stays per statement (issue #10).
- A `partial` apply (a constraint validation failed after the rest committed) prints `Apply partly complete: …`, writes status `partial` and returns 1 (R-DTASK-005, AC-DTASK-026, CS-SAFE-007, liam-selfors/dmt#7).
- Every refused apply writes `run_results.json` with status `refused`, as the committed code did and no criterion checked for a stale plan or preflight violations (R-DTASK-005, AC-DTASK-006, AC-DTASK-022).
- A plan that adds a required column without a default to a table with rows is refused with a message that says what to do; it used to be shown as additive and fail inside the apply (R-DTASK-015, AC-DTASK-027, AC-DTASK-028, liam-selfors/dmt#42).
- A refused column is a diagnostic `E501` on stderr and a `refusals` item in `plan.json`, and a refused plan returns 2, the code for a refusal by policy; `dmt apply --plan` on that file refuses too (D13, R-DTASK-015, AC-DTASK-027, AC-DTASK-028, CS-SAFE-014, liam-selfors/dmt#50).
- A plan that changes a table a native foreign key depends on is refused with E502 on DuckDB (R-DTASK-016, AC-DTASK-030, liam-selfors/dmt#63).
- E502's advice is now a step dmt can do: set the key to test and apply the referencing entity with `--select`; self-referencing keys are never refused (R-DTASK-016, AC-DTASK-030, AC-DTASK-031, D15, liam-selfors/dmt#65).
- An apply that doesn't converge on a raw default prints the exact `default: {sql: ...}` line to write (D16, R-DTASK-017, AC-DTASK-032).
- `dmt test` and the has-rows check use `align_names` (R-DTASK-018, AC-DTASK-033, #81).
- A failed extension step says what to ask for (D18, R-DTASK-019, AC-DTASK-034, #75).
- A refused schema says which right to grant; the extension hint only on a permission error; convergence after `--select` says it covers the selection; singular preflight counts (D19, R-DTASK-010, R-DTASK-012, R-DTASK-019, R-DTASK-020, AC-DTASK-019, AC-DTASK-020, AC-DTASK-021, AC-DTASK-034, AC-DTASK-035).
- `dmt plan` and `dmt apply` of a project with no entities say so and point to the import, before they connect (D21, R-DTASK-021, AC-DTASK-036, liam-selfors/dmt#89).
- The plan summary says how many changes existing rows can refuse (D20, R-DTASK-004, AC-DTASK-037).
- AC-DTASK-001's project has one entity, since a project with none isn't planned (#89); the behaviour is unchanged.
