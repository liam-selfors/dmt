# AC-ERDG-003

Covers: R-ERDG-003
Kind: generated-test

```gherkin
Given dbt_links {"core.customer": {"sources": ["source.a.core.customer"], "models": ["model.a.stg"]}}
When build_graph is called
Then customer dbt is that value and orders dbt is {"sources": [], "models": []}
```
