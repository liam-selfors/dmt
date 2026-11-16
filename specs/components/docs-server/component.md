---
id: comp-docs-server
title: Docs Server
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-ERD-EXPLORATION]
sealed: false
---

# Docs Server

## Purpose

Serves a generated docs directory over HTTP on the local machine (by default loopback only) so the model documentation can be browsed or shared on a trusted network, read-only.

## Scope

**In scope:** a static, read-only HTTP server for a directory; host and port selection; opening a browser.

**Out of scope:** authentication; TLS; hosting in production (publish the static files instead).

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
