# AC-GRAPH-002

Covers: R-GRAPH-002
Kind: generated-test

```gherkin
Given entities a (references c), b (references nothing), c (references source.s.erp.t), d (references a and b), and source table source.s.erp.t
When deploy_order is called
Then it returns [entity.s.b, entity.s.c, entity.s.a, entity.s.d]
```
