# AC-VINT-002

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given a chain line -> orders -> customer -> region and an unconnected node z
When neighborhood(graph, ["orders"], 1), shortestPath(graph, "line", "region"), shortestPath(graph, "line", "z") and shortestPath(graph, "z", "z") are called
Then the results are ["customer", "line", "orders"], ["line", "orders", "customer", "region"], [] and ["z"]
```
