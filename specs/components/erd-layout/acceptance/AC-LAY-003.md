# AC-LAY-003

Covers: R-LAY-003
Kind: generated-test

The graph is a literal ErdGraph dict built in the test; `erd-layout` never loads `erd-graph`, so the test defines no function named after `erd-graph`'s interface (use a name such as `make_graph` for a fixture helper).

```gherkin
Given layer 0 nodes p1 and p2 and layer 1 nodes ca (references p2), cb (references p1) and cc (references p1 and p2), all one connected component, so that id order alone would put ca above cb
When layout is called with LR
Then p1 is above p2, and the layer 1 order from top is cb, cc, ca (the edges do not cross)
```
