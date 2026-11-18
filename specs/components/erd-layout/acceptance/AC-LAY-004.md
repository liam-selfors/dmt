# AC-LAY-004

Covers: R-LAY-004
Kind: generated-test

The graph is a literal ErdGraph dict built in the test; `erd-layout` never loads `erd-graph`, so the test defines no function named after `erd-graph`'s interface (use a name such as `make_graph` for a fixture helper).

```gherkin
Given two components, one with 3 nodes and one with 1 node
When layout is called with LR
Then the 3-node component occupies y from 0 and the single node is below it by at least 80, and no two node rectangles intersect
```
