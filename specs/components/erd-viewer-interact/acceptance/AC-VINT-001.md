# AC-VINT-001

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given the evaluated script and a graph with nodes customer (columns id, email; description "people"), customer_profile, orders (column customer_id) and region
When search(graph, "customer"), search(graph, "EMAIL"), search(graph, "people"), search(graph, "  ") are called
Then the first ranks customer (100) before customer_profile (80) then orders (40, match column, column customer_id); the second returns customer with match column; the third customer with score 20; the fourth []
```
