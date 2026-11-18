# AC-VINT-002

Covers: R-VINT-001
Kind: generated-test

The graph is a literal ErdGraph object built in the test (node ids are the names); the test defines no function named after `erd-graph`'s interface (use a name such as `make_graph` for a fixture helper).

```gherkin
Given a chain line -> orders -> customer -> region and an unconnected node z
When neighborhood(graph, ["orders"], 1), shortestPath(graph, "line", "region"), shortestPath(graph, "line", "z") and shortestPath(graph, "z", "z") are called
Then the results are ["customer", "line", "orders"], ["line", "orders", "customer", "region"], [] and ["z"]
```
