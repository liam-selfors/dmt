---
id: comp-diff-engine
title: Diff Engine
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-type-system, comp-dialect-core]
realizes: [P-SAFE-MIGRATION, P-REVERSE-ENGINEER]
sealed: false
---

# Diff Engine

## Purpose

Compares the desired model (a manifest) with a target's actual state (a catalog) and lists every difference as a classified change (tables, columns, types, nullability, defaults, comments, keys, foreign keys, checks, indexes, grants and physical options), never proposing to drop a table dmt did not deploy.

## Scope

**In scope:** matching tables and columns (including renames), type, nullability, default and comment comparison, structural constraint matching, grants and physical options via the previous manifest, change classification.

**Out of scope:** ordering and rendering SQL (migration-planner); choosing enforcement modes (dialect-core).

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
- `validate_constraint` for a check or foreign key that exists in the catalog but is not validated (R-DIFF-014, AC-DIFF-018, liam-selfors/dmt#7).
- The kind table in `ChangeSet.md` lists `drop_constraint` before `add_constraint`, so R-DIFF-012's sort agrees with AC-DIFF-007, AC-DIFF-013, AC-DIFF-016 and AC-DIFF-017, and a changed check is dropped before it is added again under the same name.
- What the committed code did and no criterion checked: no physical options and an empty mapping are equal, `rebuild_table` comes with no index or comment change (it creates them itself, so a second one would fail), and a constraint of mode `test` never takes the catalog constraint that an enforced one matches (R-DIFF-006, R-DIFF-011, AC-DIFF-019, AC-DIFF-020).
- A renamed table that is also rebuilt still produces its `rename_table`, as the committed code did (R-DIFF-011, AC-DIFF-021).
- What the committed code did and no criterion checked: a foreign key to a table that the catalog does not hold is compared by the name the catalog gives, so it is not dropped and added again on every plan, and the default of a column that is identity on either side is not compared (R-DIFF-005, R-DIFF-006, AC-DIFF-022, AC-DIFF-023).
- AC-DIFF-001's fake dialect has its own capabilities, so running every component's tests in one process gives the same results.
- A check that only adds values to the list it replaces says which check it widens, in `detail.widens` (R-DIFF-015, AC-DIFF-024, AC-DIFF-025, liam-selfors/dmt#25).
- Checks and indexes match by the name the platform stores, so a name longer than its limit converges (R-DIFF-016, AC-DIFF-026, liam-selfors/dmt#38).
- An added column that has a description also gets its `alter_column_comment`, so one apply adds both; the comment used to wait for the next plan (R-DIFF-003, AC-DIFF-027, liam-selfors/dmt#42).
- An entity's node in `previous` is found by `unique_id`, so a renamed table whose physical options changed is rebuilt, as the committed code did (R-DIFF-011; migration-planner AC-PLAN-020).
- A native foreign key that the model sets to `test` is dropped even where the dialect can't drop constraints, and a kept constraint is reported as a warning (R-DIFF-008, AC-DIFF-014, D15, liam-selfors/dmt#65).
- A raw SQL default is compared with the catalog's as an expression, never through `render_default` (D16, R-DIFF-005, AC-DIFF-028).
- A raw default is compared with the catalog's printed default, casts included (D16, R-DIFF-005, AC-DIFF-028).
- `default: null` means no default, a leading-zero number is refused, and numeric literal defaults compare by exact decimal value (D16).
- An exact-spelling name match wins over a case-insensitive one (R-DIFF-017, AC-DIFF-030, #81).
- Adding a constraint to an existing table is `safe`, like making a column NOT NULL: neither loses data (D20, AC-DIFF-037).
- An index whose method or opclass changed is dropped and created again (D18, R-DIFF-018, AC-DIFF-031, #75).
- An enum column matches a `string` whose `accepted_values` are its labels; what a model can't hold is left alone and listed in `unmanaged`; a generated column's type, nullability and default are never changed; a raw default that is a `serial` column's own is no identity warning; and a check written as the database prints it plans no change (D21, R-DIFF-007, R-DIFF-019, R-DIFF-020, R-DIFF-021, AC-DIFF-032 to AC-DIFF-036, #79, #80).
- Criteria for comments, exact-spelling preference, text equivalence of checks that don't parse, and renames whose target already exists (R-DIFF-001, R-DIFF-003, R-DIFF-005, R-DIFF-007, R-DIFF-017, AC-DIFF-038 to AC-DIFF-042); the behaviour is unchanged.
- `testing.md` gives the fixtures criteria share, and the `Change` fields, the matching of entities to catalog tables and the raw default and comment details are spelled out; AC-DIFF-018, AC-DIFF-033 and AC-DIFF-034 are reworded. The behaviour is unchanged.
- AC-DIFF-037 gives the nullability of its columns and says the new table's check comes with its create_table; the behaviour is unchanged.
- `testing.md` says changes are compared in the R-DIFF-012 order and that a dialect described only by its capabilities is the duckdb-named fake one; R-DIFF-020's index warning names the desired index. The behaviour is unchanged.
- On a dialect that keeps no constraint names, a check that doesn't parse is dropped as dmt's own only when a previous check is missing from the database, and left with a warning when it can't be told apart (D21, R-DIFF-020, AC-DIFF-043).
