# AC-VINT-002

Covers: R-VINT-001
Kind: generated-test

Graph `G`: nodes line, orders, customer, region (schema core) and z (schema sales), ids the names; edges fk_l_o line → orders, fk_o_c orders → customer, fk_c_r customer → region.

```gherkin
Given the asset run through asset_runner
When neighborhood(G, ["orders"], 1), neighborhood(G, ["orders"], 0), shortestPath(G, "line", "region"), shortestPath(G, "line", "z") and shortestPath(G, "z", "z") are called
Then the results are ["customer", "line", "orders"], ["orders"], ["line", "orders", "customer", "region"], [] and ["z"]
```
