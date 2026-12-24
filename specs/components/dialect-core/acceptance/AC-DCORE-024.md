# AC-DCORE-024

Covers: R-DCORE-016
Kind: generated-test

```gherkin
Given Pg, a BaseDialect subclass whose fold_identifier lower-cases, with quoting off, and a catalog with tables shop."Customer" (columns id, "Email"; index "Ix_Email" on "Email") and shop.orders (column id)
And a manifest with entities Customer (columns id, email, Phone; index ix_email on email) and Orders (columns id, Email) in schema shop
When align_names(manifest, catalog, Pg()) runs
Then the returned manifest names the entities Customer and orders, Customer's columns id, Email and Phone with its index Ix_Email on Email, and Orders' columns id and email, the given manifest is unchanged, and the returned dialect quotes "Customer", "Email" and "Ix_Email" and nothing else that was not quoted before
And with a catalog that has no name Pg would fold differently, align_names returns the given manifest and dialect objects
And with a catalog whose table shop."Customer" has columns "Email" and "EMAIL", a model column EMAIL of entity Customer keeps that spelling, and a model column email raises ValueError naming "Email" and "EMAIL"
```
