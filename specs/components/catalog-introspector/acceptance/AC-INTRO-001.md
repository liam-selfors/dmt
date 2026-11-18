# AC-INTRO-001

Covers: R-INTRO-001
Kind: generated-test

```gherkin
Given a manifest with entities entity.p.a (schema "Core"), entity.p.b (schema "core"), entity.p.c (schema "sales") and a source source.p.erp.x (schema "erp")
When schemas_for is called with extra ["audit", "SALES"]
Then the result is ["audit", "Core", "sales"]

Given the same manifest
When schemas_for is called with extra None
Then the result is ["Core", "sales"]

Given a manifest with no nodes
When schemas_for is called with extra ["z", "A"]
Then the result is ["A", "z"]
```
