---
id: P-REFERENTIAL-INTEGRITY
title: Referential Integrity Holds on Every Platform
status: draft
owners: [dmt-core]
---

# Referential Integrity Holds on Every Platform

## Purpose

Every declared key and relationship is upheld: natively where the
platform enforces it, and by generated integrity tests wherever the
platform only records it or cannot declare it, so the guarantee does not
depend on the warehouse.

## Scope

In scope: enforcement-mode resolution, integrity tests, test reporting.
Out of scope: repairing violating data.

## Capability scenarios

### CS-RI-001
Covers: P-REFERENTIAL-INTEGRITY
Kind: generated-test

```gherkin
Given an applied duckdb project where orders references customer with
  enforcement "test", and a row in orders whose customer_id has no
  customer row
When "dmt test" runs
Then it exits 1 and the failing test names the foreign key and reports 1
  violating row
```

### CS-RI-002
Covers: P-REFERENTIAL-INTEGRITY
Kind: generated-test

```gherkin
Given the same project applied to a postgres target
When a row with an unknown customer_id is inserted into orders
Then postgres rejects the insert with a foreign key violation
```
