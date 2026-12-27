---
id: comp-deploy-executor
title: Deploy Executor
status: draft
owners: [dmt-core]
depends_on: [comp-migration-planner, comp-connectors, comp-dialect-core, comp-manifest-types, comp-dmt-logging]
realizes: [P-SAFE-MIGRATION]
sealed: false
---

# Deploy Executor

## Purpose

Applies a plan to a target safely: refuses destructive plans unless allowed, holds a per-project deploy lock so two applies never interleave, runs hooks and steps in one transaction where the platform supports transactional DDL, records every apply in an audit table together with the applied manifest that later diffs use as the previous state, and reports each step's outcome.

## Scope

**In scope:** destructive gating, audit tables, the deploy lock, hooks, transactional and sequential execution, step results, reading the previous manifest, breaking a stale lock.

**Out of scope:** planning (migration-planner); writing run_results.json (deploy-task).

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
- apply.step.done is logged once per change (migration-planner group_steps group) rather than once per statement; apply.step.error still names the failing statement's index (issue #10).
- Steps in the plan's `validate` phase run after the main transaction commits, one transaction per change, and a failed validation makes the apply `partial` rather than undoing it (R-EXEC-004, R-EXEC-005, R-EXEC-006, R-EXEC-009, AC-EXEC-010, liam-selfors/dmt#7).
- An audit schema that exists isn't created again on PostgreSQL (D19, R-EXEC-002, AC-EXEC-011).
- The audit schema exists only when `stored_name(audit_schema)` is listed, so `Audit` rendered unquoted is created even when only `"Audit"` is stored (D19, R-EXEC-002, AC-EXEC-012).
