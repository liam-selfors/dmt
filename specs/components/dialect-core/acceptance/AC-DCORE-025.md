# AC-DCORE-025

Covers: R-DCORE-017
Kind: generated-test

```gherkin
Given Pg, a BaseDialect subclass whose fold_identifier lower-cases, and catalog rows with tables shop.Customer and shop.customer, each with a column id
When Pg().build_catalog(rows) runs
Then it raises ValueError whose message is 'tables shop."Customer", shop.customer differ only in case; dmt can\'t manage them'
And with rows for shop.Customer and shop.orders it returns a catalog with both tables
```
