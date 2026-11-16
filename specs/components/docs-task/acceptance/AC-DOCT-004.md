# AC-DOCT-004

Covers: R-DOCT-004
Kind: generated-test

```gherkin
Given that three-entity project (customer, orders references customer, line references orders)
When main(["erd", "export", "--project-dir", dir, "--format", "mermaid"]) and main(["erd", "export", "--project-dir", dir, "--format", "mermaid", "-s", "orders", "--out", "o.mmd"]) run
Then the first prints an erDiagram with three entity blocks and two relationship lines; the second writes o.mmd with one entity block and no relationship lines and prints "Wrote"
```
