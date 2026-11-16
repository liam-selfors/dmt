# AC-SRV-001

Covers: R-SRV-001
Kind: generated-test

```gherkin
Given a directory with index.html "<h1>x</h1>" and graph.json "{}"
When make_server(dir, port=0) is served in a thread and GET /, GET /graph.json and HEAD / are requested
Then they return 200 with the file bodies (HEAD without body), content types text/html; charset=utf-8 and application/json, and Cache-Control no-store
```
