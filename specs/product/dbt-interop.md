---
id: P-DBT-INTEROP
title: dmt and dbt Work Together
status: draft
owners: [dmt-core]
---

# dmt and dbt Work Together

## Purpose

The model dmt deploys becomes dbt's starting point: dmt exports dbt
sources with tests and model contracts derived from its keys and
constraints, reads dbt's artifacts to show dbt lineage on the ERD, and
shares dbt's profiles file.

## Scope

In scope: dbt YAML export, dbt artifact import, profile sharing. Out of
scope: running dbt.

## Capability scenarios

### CS-DBT-001
Covers: P-DBT-INTEROP
Kind: generated-test

```gherkin
Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
```

### CS-DBT-002
Covers: P-DBT-INTEROP
Kind: generated-test

```gherkin
Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
```
