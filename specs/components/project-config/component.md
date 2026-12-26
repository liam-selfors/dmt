---
id: comp-project-config
title: Project Config
status: draft
owners: [dmt-core]
depends_on: [comp-dmt-logging]
realizes: [P-MODEL-AS-CODE, P-DBT-INTEROP]
uses_var: [VAR-DMT-PROFILES-DIR, VAR-DMT-TARGET]
sealed: false
---

# Project Config

## Purpose

Loads a dmt project's dmt_project.yml and the selected target from profiles.yml, exactly as its interface data documents define them, renders Jinja in configuration and model text with env_var, var and target, and computes the folder-scoped config that applies to a model file's directory.

## Scope

**In scope:** dmt_project.yml loading and validation, profile and target resolution including the ~/.dbt fallback, Jinja rendering, folder config merging, registering credentials as secrets.

**Out of scope:** model file discovery (model-file-loader), packages.yml (package-manager), opening connections.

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
- `defaults.constraint_validation` (`immediate` or `deferred`) (R-CFG-002, AC-CFG-001, AC-CFG-002, liam-selfors/dmt#7).
- An optional top-level key of `dmt_project.yml` with no value takes its default: what the committed code did for the mappings and hooks and no criterion checked, now for every optional key (R-CFG-001, AC-CFG-008).
- Folder keys that YAML does not read as strings are ignored, as the committed code did and no criterion checked (R-CFG-007, AC-CFG-009).
- Model files and configuration are rendered in a sandbox with only `env_var`, `var` and `target` defined, so a template cannot reach Python internals or Jinja's default globals (R-CFG-003, AC-CFG-010, D12).
- `postgres: {extensions: [...]}` in `dmt_project.yml` (D18, R-CFG-008, AC-CFG-011, #75).
