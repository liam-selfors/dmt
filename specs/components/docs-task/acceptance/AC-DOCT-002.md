# AC-DOCT-002

Covers: R-DOCT-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and three entities with two foreign keys
When main(["docs", "generate", "--project-dir", dir]) runs, and with "--with-plan" before any plan exists
Then the first returns 0, target/docs/index.html exists, target/docs/graph.json has 3 nodes, 2 edges and a keys layout position for every node, and stdout contains "Docs written to"; the second returns 1 printing "no plan found: run dmt plan"
```
