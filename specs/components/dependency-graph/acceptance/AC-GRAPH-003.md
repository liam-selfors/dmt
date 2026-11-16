# AC-GRAPH-003

Covers: R-GRAPH-003
Kind: generated-test

```gherkin
Given entities x (references y and z), y (references x), z (references nothing), w (references x), and v (references itself only)
When deploy_order and cyclic_foreign_keys are called
Then deploy_order returns [entity.s.v, entity.s.z, entity.s.x, entity.s.y, entity.s.w]
```
