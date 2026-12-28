---
id: comp-dialect-core
title: Dialect Core
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-type-system]
realizes: [P-MULTI-PLATFORM-DDL, P-REFERENTIAL-INTEGRITY]
sealed: false
---

# Dialect Core

## Purpose

Defines what a dialect is: the capability matrix a platform declares, how each constraint's enforcement mode is resolved from it, and an ANSI base dialect whose statement renderers, type mapping, introspection queries and integrity-test queries every platform dialect inherits and overrides only where its SQL differs.

## Scope

**In scope:** the Dialect protocol, Capabilities, enforcement resolution, accepted-value checks, the ANSI BaseDialect, SQL literal quoting, catalog row shapes and catalog building.

**Out of scope:** platform specifics (each dialect-*), executing SQL (connectors).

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
- `add_constraint_warning` hook, `None` in the base (issue #11).
- `not_valid` capability, `add_constraint(..., not_valid=True)`, `validate_constraint`, and `is_validated` in the catalog rows recorded as `meta.unvalidated_constraints` (R-DCORE-010, AC-DCORE-016, liam-selfors/dmt#7).
- `rebuild_table` keeps the names of accepted-value checks, so the rebuilt table still enforces them; `normalize_default` strips only a cast that ends the text, and only parentheses that enclose all of it; the base `logical_type` inverts its own `DOUBLE PRECISION` and `TIMESTAMP WITH TIME ZONE`, as R-DCORE-008 needs; a null list reads as empty. Apart from the parentheses, this is what the committed code did and no criterion checked (R-DCORE-005, AC-DCORE-017).
- `build_catalog` keeps every constraint when several share a name, one check for each row, and reads an optional `constraint_id` (R-DCORE-011, AC-DCORE-018, liam-selfors/dmt#41).
- The check of `accepted_values` quotes a column name that needs it, such as a reserved word; it used to render invalid SQL (R-DCORE-003, AC-DCORE-019, liam-selfors/dmt#44).
- A raw SQL default (`default_sql`) is rendered as given on every dialect (D16, R-DCORE-012, AC-DCORE-020).
- `capabilities` stays a class attribute, so a subclass can override it with a property (R-DCORE-013, AC-DCORE-021).
- Catalog columns keep the default as the database prints it in `default_printed` (D16, R-DCORE-014, AC-DCORE-022).
- `fold_identifier`, `with_stored_names` and `align_names` (R-DCORE-015, R-DCORE-016, #81).
- `build_catalog` keeps tables whose names differ only in case apart and marks them; `align_names` refuses a model that names them (R-DCORE-017, AC-DCORE-025, #81).
- Index method and opclass, and the catalog `platform` (D18, R-DCORE-018, AC-DCORE-026, #75).
- Catalog rows may list every schema, read into `platform.postgres.schemas` (D19, R-DCORE-018, AC-DCORE-026).
- `stored_name` gives the name an identifier refers to as stored: as written when it is rendered quoted, else folded (D19, R-DCORE-021, AC-DCORE-031).
- `build_catalog` reads enum labels, generated columns and views, and lists what a model can't hold in `meta.unmodelled` (D21, R-DCORE-019, R-DCORE-020, AC-DCORE-027, AC-DCORE-028, AC-DCORE-029, AC-DCORE-030, #80).
