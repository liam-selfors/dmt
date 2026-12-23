---
id: comp-model-linter
title: Model Linter
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types]
realizes: [P-GOVERNANCE]
sealed: false
---

# Model Linter

## Purpose

Checks a compiled manifest against an organization's modelling standards with a fixed set of configurable rules (keys, documentation, naming, reserved words, classification of personal data, foreign key hygiene, width, constraints with no fixture) and reports each violation with its rule, severity and location.

## Scope

**In scope:** the rule set, rule configuration and severities, findings.

**Out of scope:** fixing findings automatically; checks that need a warehouse.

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
- `require-fixture` rule (default `off`) and the `fixtures` argument of `lint`: warns about constraints that no constraint fixture names (R-LINT-005, AC-LINT-006, liam-selfors/dmt#5).
- A severity of `false` is `off`, because YAML reads an unquoted `off` that way (R-LINT-003, AC-LINT-007, liam-selfors/dmt#45).
