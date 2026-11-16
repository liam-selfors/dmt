---
id: VAR-DMT-TEST-POSTGRES-DSN
title: DMT_TEST_POSTGRES_DSN
status: draft
owners: [dmt-core]
---

# DMT_TEST_POSTGRES_DSN

- **name:** `DMT_TEST_POSTGRES_DSN`
- **required:** optional
- **type:** connection-string
- **description:** libpq connection string of a disposable PostgreSQL database used only by verification tests that need a live server; tests that need it are skipped when it is unset. Tests create and drop their own uniquely named schemas.
- **sensitivity:** non-secret
- **example:** `postgresql://localhost/postgres`
