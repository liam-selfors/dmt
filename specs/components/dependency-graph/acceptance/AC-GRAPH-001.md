# AC-GRAPH-001

Covers: R-GRAPH-001
Kind: generated-test

```gherkin
Given a manifest where orders references customer twice (two foreign keys) and product once, and customer references nothing
When parents and children are called
Then parents(orders) is [entity.s.customer, entity.s.product], children(customer) is [entity.s.orders], parents(customer) is [],
  and parents("entity.s.nope") raises GraphError
```
