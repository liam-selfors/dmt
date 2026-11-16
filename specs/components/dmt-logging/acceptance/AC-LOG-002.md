# AC-LOG-002

Covers: R-LOG-002
Kind: generated-test

```gherkin
Given configure(fmt="json", stream=buf)
When log("info", "compile.done", "compiled 3 nodes", nodes=3, path=Path("/x")) is called
Then buf holds one line that parses as JSON with keys in the order ts, level, event, msg,
  invocation_id, nodes, path, with nodes 3 and path "/x", and ts ending in "Z"
```
