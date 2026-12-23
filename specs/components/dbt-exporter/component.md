---
id: comp-dbt-exporter
title: dbt Exporter
status: draft
owners: [dmt-core]
depends_on: [comp-manifest-types, comp-dialect-core]
realizes: [P-DBT-INTEROP]
sealed: false
---

# dbt Exporter

## Purpose

Exports the model as dbt project files: one sources YAML per schema whose tables and columns carry dmt's descriptions, types, tags, classification and data tests derived from its keys, foreign keys and accepted values, and optionally enforced model contracts with staging models, so dbt work builds directly on the tables dmt deploys.

## Scope

**In scope:** sources YAML, data tests, model contracts YAML, staging model SQL, deterministic output.

**Out of scope:** running dbt; dbt project scaffolding beyond these files.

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
- Exported YAML is written with template escaping, so dbt reads the model's text literally (R-DBTX-005, AC-DBTX-006, D12).
