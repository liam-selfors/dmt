---
id: comp-package-manager
title: Package Manager
status: draft
owners: [dmt-core]
depends_on: [comp-project-config]
realizes: [P-MODEL-AS-CODE]
sealed: false
---

# Package Manager

## Purpose

Installs the dmt packages a project declares in packages.yml (shared, versioned model libraries such as conformed dimensions) from local paths or git, including the packages they declare in turn, and pins every git package to an exact commit in package-lock.yml so installs are reproducible.

## Scope

**In scope:** reading packages.yml, installing local and git packages transitively, the lock file, cleaning the install directory.

**Out of scope:** a package registry or hub; resolving version ranges.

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
