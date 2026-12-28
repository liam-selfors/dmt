---
id: comp-migration-planner
title: Migration Planner
status: draft
owners: [dmt-core]
depends_on: [comp-diff-engine, comp-dependency-graph, comp-dialect-core, comp-manifest-types]
realizes: [P-SAFE-MIGRATION, P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Migration Planner

## Purpose

Turns the differences between a manifest and a target's catalog into an ordered, dialect-rendered deployment plan: it resolves every constraint's enforcement mode, validates physical options, orders schema, table, column, constraint, index, comment, grant and drop statements so each one's prerequisites exist, defers foreign keys that close a cycle, falls back to a table rebuild when the platform cannot alter in place, and records each step's change classification.

## Scope

**In scope:** enforcement and physical validation, phase ordering, cycle deferral, rebuild fallback, selection filtering, plan.json and plan.sql.

**Out of scope:** executing statements (deploy-executor); computing differences (diff-engine).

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
- Warnings from `dialect.add_constraint_warning` for constraints added to existing tables (R-PLAN-012, issue #11).
- group_steps (R-PLAN-011) makes a change, a run of consecutive steps sharing description, kind, classification and unique id, the one unit that render_sql, the plan summary and dmt apply count; summary now counts groups, create_schema included (issue #10).
- A replaced index (drop_index and add_index of the same schema and name) is dropped in the drop_constraint phase, before it is re-created in the index phase, so changing an index's columns under the same name applies (R-PLAN-003, AC-PLAN-017, issue #14).
- `constraint_validation: deferred`: checks and foreign keys added to existing tables are rendered `NOT VALID` and validated in a new last phase, `validate`; `validate_constraint` changes render there too (R-PLAN-003, R-PLAN-013, AC-PLAN-018, AC-PLAN-019, liam-selfors/dmt#7).
- A table that is renamed and rebuilt in one plan is copied from its new name; the rebuild used to read the old name, which the rename had already removed (R-PLAN-014, AC-PLAN-020).
- A created table with a foreign key in a cycle gets all of its foreign keys; the ones outside the cycle used to be lost. Errors for tables that cannot be created name each table, as the committed code did (R-PLAN-004, R-PLAN-015, AC-PLAN-021, AC-PLAN-022).
- The index criteria name the step kind `add_index`, as the plan does, and no longer an argument `plan` does not take (AC-PLAN-011, AC-PLAN-017).
- A rebuild that only widens a list of accepted values, with at most added columns and comments next to it, is `safe`, so it applies without `--allow-destructive` (R-PLAN-005, R-PLAN-016, AC-PLAN-023, AC-PLAN-024, liam-selfors/dmt#25).
- What the committed code did and no criterion checked: tables are rebuilt in deploy order, and the previous column handed to `alter_column_type` is found ignoring case, so a catalog that stores names in another case does not turn a widening into a rebuild (R-PLAN-002, R-PLAN-003, AC-PLAN-025, AC-PLAN-026). A replaced index of a table that is renamed in the same plan is dropped by the old table name, on platforms whose `DROP INDEX` names the table (R-PLAN-003, AC-PLAN-027). `not_valid` is only passed to `add_constraint` when it is true, since the Snowflake and BigQuery renderers do not take it (R-PLAN-013, AC-PLAN-028). The steps the planner adds on its own keep their kinds, relation keys and descriptions, now written down (R-PLAN-017, AC-PLAN-029, AC-PLAN-030).
- A rebuild that only adds identity columns is safe (R-PLAN-016, AC-PLAN-031, liam-selfors/dmt#48).
- Indexes are also dropped and recreated around adding a NOT NULL column (R-PLAN-010, AC-PLAN-032, liam-selfors/dmt#62).
- On a dialect that can't drop constraints, a rebuild no longer drops the table's foreign keys first, a rebuild that removes a foreign key is `safe` and its reason names the key (R-PLAN-005, R-PLAN-016, AC-PLAN-033, D15, liam-selfors/dmt#65).
- Plans use `align_names`, so a stored name the platform would fold is quoted and matched (R-PLAN-018, AC-PLAN-035, #81).
- Extensions are created first, and opclasses resolve to one schema (D18, R-PLAN-019, R-PLAN-020, AC-PLAN-036, AC-PLAN-037, #75).
- An opclass that declared extensions in different schemas could provide gets its own message (D18, R-PLAN-020, AC-PLAN-037).
- No `create_schema` step for a schema that exists on PostgreSQL (D19, R-PLAN-019, R-PLAN-021, AC-PLAN-038).
- A schema exists only when `stored_name` of the modelled name is in the catalog's list, so `Sales` rendered unquoted no longer matches a stored `"Sales"`; the same rule decides whether an extension is installed in its declared schema (D19, R-PLAN-019, R-PLAN-021, AC-PLAN-043).
- A rebuild that would lose something the model can't hold is never `safe`, and a warning names what it loses (D21, R-PLAN-016, R-PLAN-022, AC-PLAN-039, #80).
- Where an index blocks an ALTER, a change of a table with an index the model can't hold is refused when it is planned (D21, R-PLAN-023, AC-PLAN-040, #80).
- Opclasses are resolved only when the catalog's platform has `postgres`, so a catalog with only `views` leaves them as written (D18, D21, R-PLAN-020, AC-PLAN-044).
- Criteria for the order of drops and validations, an opclass of another method, and a rebuild that drops an unrelated check (R-PLAN-003, R-PLAN-016, R-PLAN-020, AC-PLAN-046 to AC-PLAN-048); the behaviour is unchanged.
- Every step says whether existing rows can make it fail, in `can_be_refused`, and a constraint added to an existing table counts as `safe` (D20, R-PLAN-024, AC-PLAN-003, AC-PLAN-018, AC-PLAN-041, AC-PLAN-042).
- The foreign keys that a cycle moves out of `create_table` stay `additive`, with `can_be_refused` false, since their table is new (D20, R-PLAN-004, AC-PLAN-045).
- `testing.md` gives the fixtures criteria share (`Pg`, `Lake`) and how statements, steps and groups relate; the extension step, the order of validations and where `unmanaged` and `warnings` come from are spelled out, and AC-PLAN-003, AC-PLAN-034, AC-PLAN-036, AC-PLAN-038, AC-PLAN-043, AC-PLAN-044, AC-PLAN-047 and AC-PLAN-048 are reworded. The behaviour is unchanged.
- AC-PLAN-042 uses `Lake` from testing.md and is split into one scenario per dialect, and AC-PLAN-045 says why both keys of the cycle are added; the behaviour is unchanged.
