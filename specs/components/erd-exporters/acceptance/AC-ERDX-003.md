# AC-ERDX-003

Covers: R-ERDX-002
Kind: generated-test

```gherkin
Given the same graph
When export(graph, "svg") is called
Then xml.etree.ElementTree parses it, it has 2 g elements of class node and 1 path of class edge, and its width equals the layout width plus 40
```
