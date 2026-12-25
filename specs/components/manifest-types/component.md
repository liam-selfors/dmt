---
id: comp-manifest-types
title: Manifest Types
status: draft
owners: [dmt-core]
depends_on: []
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Manifest Types

## Purpose

Defines the in-memory shape of a compiled model (nodes, columns, keys, constraints, indexes, grants) shared by every dmt component, its lossless JSON form as written to target/manifest.json, the metadata block every dmt artifact carries, and the node checksum used to detect modified nodes.

## Scope

**In scope:** the data classes, JSON round trip, artifact metadata, reading and writing manifest files, node checksums, relation keys, the dmt version string.

**Out of scope:** building a manifest from model files (model-compiler); validating model semantics.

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
- Version 0.1.0a2. The version is stated in R-MAN-006 instead of the interface, so a release no longer changes what every dependent reads.
- Version 0.1.0a3.
- Version 0.1.0a4.
- Version 0.1.0a5.
- Version 0.1.0a6.
- Version 0.1.0a7.
- `Manifest.api`, left out of the JSON when there is none (D11, R-MAN-008, AC-MAN-008, liam-selfors/dmt#32).
- The version is read from pyproject.toml or the installed distribution, not written into the code (D14, liam-selfors/dmt#52).
- `Column.default_sql` marks a raw SQL default, written only when true so existing checksums stay the same (D16, R-MAN-009, AC-MAN-009).
- `Column.default_printed` keeps a catalog default as the database prints it (D16, R-MAN-009, AC-MAN-009).
- `Index.postgres` and `Manifest.platform` (D18, R-MAN-010, AC-MAN-010, #75).
