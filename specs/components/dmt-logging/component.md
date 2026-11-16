---
id: comp-dmt-logging
title: dmt Logging
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-GOVERNANCE]
uses_var: [VAR-DMT-LOG-FORMAT]
sealed: false
---

# dmt Logging

## Purpose

Emits dmt's log events as human-readable text or one JSON object per line, to a stream and optionally a file, and removes every registered secret value from everything it writes, so logs are safe to keep in CI systems and audit stores.

## Scope

**In scope:** event emission, text and JSON formats, levels, file sink, secret registration and redaction, the invocation id.

**Out of scope:** deciding what to log (callers), log rotation.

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
