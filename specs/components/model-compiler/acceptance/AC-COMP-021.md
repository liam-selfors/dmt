# AC-COMP-021

Covers: R-COMP-020
Kind: generated-test

```gherkin
Given a project shop whose models/a.yml declares entities zeta, alpha and mid in that order and a source raw with table t, and an installed package dims declaring entity beta
When compile_project runs
Then list(manifest.nodes) is ["entity.dims.beta", "entity.shop.alpha", "entity.shop.mid", "entity.shop.zeta", "source.shop.raw.t"]
```
