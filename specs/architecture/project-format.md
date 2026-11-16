---
id: arch-project-format
title: Project and Profile Format
status: draft
owners: [dmt-core]
---

# Project and Profile Format

## Purpose

Records where the project-level contract is defined. `dmt_project.yml`,
Jinja rendering and `profiles.yml` are defined normatively in
`specs/components/project-config/interface/data/`; `packages.yml` in
`package-manager`'s interface; the `target/` artifact directory and exit
codes in `specs/glossary.md`.

## Governance

`profiles.yml` deliberately keeps dbt's shape so one file serves both
tools; a change that breaks that compatibility needs a decision record.

## Change log

- Initial draft; normative content moved into component interfaces.
