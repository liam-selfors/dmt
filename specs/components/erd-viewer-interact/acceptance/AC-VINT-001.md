# AC-VINT-001

Covers: R-VINT-001
Kind: generated-test

Graph: nodes customer (columns id, email; description "people"), customer_profile, orders (column customer_id) and region; ids are the names; no edges.

```gherkin
Given the asset run through asset_runner
When search(graph, "customer"), search(graph, "customer", 2), search(graph, "EMAIL"), search(graph, "people") and search(graph, "  ") are called
Then the first is [{id: "customer", score: 100, match: "name", column: null}, {id: "customer_profile", score: 80, match: "name", column: null}, {id: "orders", score: 40, match: "column", column: "customer_id"}]
And the second is its first two entries; the third [{id: "customer", score: 40, match: "column", column: "email"}]; the fourth [{id: "customer", score: 20, match: "description", column: null}]; the fifth []
```
