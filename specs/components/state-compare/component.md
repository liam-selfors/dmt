---
id: comp-state-compare
title: State Compare
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# State Compare

## Purpose

Compares the current manifest with a previous one (for example the manifest of the last production deployment) and says, node by node, what is new, modified, removed or unchanged, so selection and CI can act only on what changed.

## Scope

**In scope:** node-level comparison by checksum, reading a previous manifest from a state directory.

**Out of scope:** column-level change detail (diff-engine compares against the live warehouse).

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
