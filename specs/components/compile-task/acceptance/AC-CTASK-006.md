# AC-CTASK-006

Covers: R-CTASK-006
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and entities customer and orders (orders references customer)
When main(["compile", "--project-dir", dir]) runs, and again after adding a reference to ref("missing_entity")
Then the first returns 0, writes target/manifest.json and prints "Compiled 2 entities, 0 sources, 1 relationships"; the second returns 1, prints a line containing "missing_entity", and leaves no new manifest
```
