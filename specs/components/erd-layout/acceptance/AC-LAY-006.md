# AC-LAY-006

Covers: R-LAY-006
Kind: generated-test

The graph is a literal ErdGraph dict built in the test; `erd-layout` never loads `erd-graph`, so the test defines no function named after `erd-graph`'s interface (use a name such as `make_graph` for a fixture helper).

```gherkin
Given the LR layout of a referencing b and a self-referencing node s
When the routes are inspected
Then the a->b route has 4 integer points starting on a left side x = a.x and ending at b.x + 240, the two middle points share x, and the s route has 4 points starting and ending at x = s.x + 240
```
