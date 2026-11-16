# AC-VINT-005

Covers: R-VINT-002
Kind: generated-test

```gherkin
Given a node named "<script>" with a column described "&" and an outgoing edge in mode "test", in a graph with its target
When detailHtml(node, graph) is called
Then the result contains "&lt;script&gt;", contains "References" and "test", contains a <table>, and does not contain "<script>"
```
