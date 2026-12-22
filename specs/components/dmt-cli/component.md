---
id: comp-dmt-cli
title: dmt CLI
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-MODEL-AS-CODE, P-GOVERNANCE]
sealed: false
---

# dmt CLI

## Purpose

The single dmt command: routes dmt <verb> to the task component implementing that verb, and prints the version and the list of verbs.

## Scope

**In scope:** the verb table, help, version, routing by path.

**Out of scope:** what each verb does; the console-script entry module (hand-written in tools/).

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
- Version 0.1.0a1 for the first alpha release (issue #15, A4).
- Version 0.1.0a2.
- Version 0.1.0a3.
- Version 0.1.0a4.
- Version 0.1.0a5.
- Version 0.1.0a6.
- Version 0.1.0a7.
- The `export` verb (D11, liam-selfors/dmt#32).
- The version is read from pyproject.toml or the installed distribution, not written into the code (D14, liam-selfors/dmt#52).
- The version is worked out on the first call and kept (liam-selfors/dmt#59).
