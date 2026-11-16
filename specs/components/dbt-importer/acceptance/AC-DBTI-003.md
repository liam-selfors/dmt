# AC-DBTI-003

Covers: R-DBTI-003
Kind: generated-test

```gherkin
Given that lineage
When link is called with ["core.customer", "core.unknown"]
Then core.customer maps to sources ["source.analytics.core.customer"] and models ["model.analytics.fct_orders", "model.analytics.stg_customer"], and core.unknown to empty lists
```
