# AC-DOCS-001

Covers: R-DOCS-001
Kind: generated-test

```gherkin
Given a manifest with three entities (two foreign keys) and project_name "shop"
When generate(manifest, <tmp>/docs) is called
Then it returns [<tmp>/docs/graph.json, <tmp>/docs/index.html]; graph.json has graph.nodes of length 3, graph.edges of length 2, layouts with keys, all and none each having a position for every node, and plan null; index.html contains <title>shop data model</title>, #dmt-erd, #dmt-search, #tab-dictionary and no #tab-changes
```
