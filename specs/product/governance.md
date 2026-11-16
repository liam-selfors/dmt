---
id: P-GOVERNANCE
title: Model Standards Are Enforced Automatically
status: draft
owners: [dmt-core]
---

# Model Standards Are Enforced Automatically

## Purpose

An organization's modelling standards (naming, documentation, keys,
classification) are checked automatically by configurable lint rules,
and every dmt run produces machine-readable logs and artifacts that CI
and audit can rely on.

## Scope

In scope: lint rules and their configuration, structured logs, secret
redaction, artifact schemas, exit codes. Out of scope: access-control
administration beyond declared grants.

## Capability scenarios

### CS-GOV-001
Covers: P-GOVERNANCE
Kind: generated-test

```gherkin
Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
```

### CS-GOV-002
Covers: P-GOVERNANCE
Kind: generated-test

```gherkin
Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
```
