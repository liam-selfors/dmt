---
id: comp-model-compiler
title: Model Compiler
status: draft
owners: [dmt-core]
depends_on: [comp-model-file-loader, comp-model-schema, comp-type-system, comp-manifest-types, comp-project-config, comp-api-compiler, comp-api-types]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Model Compiler

## Purpose

Turns a project's model files into one validated Manifest: applies folder config and defaults, expands domains, templates and column shorthands, resolves every ref and source to a unique id, canonicalizes types, and checks every key, foreign key, check and name, reporting each problem as a diagnostic at its file and line.

## Scope

**In scope:** the compile pipeline from RawDocuments to Manifest, all semantic validation, diagnostics with stable codes.

**Out of scope:** dialect-specific validation of physical options and enforcement (compile-task with the target dialect), writing manifest.json (compile-task).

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
- The manifest's `defaults` carry `constraint_validation` (R-COMP-019, liam-selfors/dmt#7).
- What the committed code did and no criterion checked: a source key naming an undeclared column is `E211`, `+enabled: 0` disables, a repeated column is still checked, and default names use the declared spelling. New: the keys of a source table with no columns are kept as written (R-COMP-003, R-COMP-006, R-COMP-008, R-COMP-018, AC-COMP-020, AC-COMP-022, AC-COMP-023, AC-COMP-024).
- The manifest lists its nodes by unique id, as the committed code did and no criterion checked (R-COMP-020, AC-COMP-021).
- An empty `+enabled` leaves entities enabled, and a repeated column of a source table is `E202`, as the committed code did and no criterion checked (R-COMP-003, R-COMP-005, AC-COMP-022, AC-COMP-025).
- A diagnostic without a line or a path leaves it out of its text instead of printing `None` (R-COMP-021, AC-COMP-026; #47).
- The `api` section becomes `Manifest.api` through `api-compiler` (D11, R-COMP-022, AC-COMP-027, liam-selfors/dmt#32).
- Number and boolean defaults are used as written, and `{sql: <text>}` compiles to a raw default after a scan that refuses `;`, `--` and `/*` outside literals (D16, R-COMP-016, R-COMP-023, AC-COMP-028, AC-COMP-029, liam-selfors/dmt#82).
- E201 names where the first declaration is (R-COMP-002, AC-COMP-030).
- `default: null` means no default, a leading-zero number is refused, and numeric literal defaults compare by exact decimal value (D16).
- Index `postgres` options, E220, E221 and the manifest `platform` (D18, R-COMP-024, AC-COMP-032, #75).
- Checks are parsed in the target's dialect first; on PostgreSQL two tables may have a check or foreign key of the same name; `check_problem` and `default_problem` tell an importer what the compiler would refuse (D21, R-COMP-015, R-COMP-017, R-COMP-025, AC-COMP-033, AC-COMP-034, AC-COMP-035, #80).
