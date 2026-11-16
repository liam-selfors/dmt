# AC-DOCT-003

Covers: R-DOCT-003
Kind: generated-test

```gherkin
Given a minimal project "shop" without target/docs, and docs-server run patched to record its arguments
When main(["docs", "serve", "--project-dir", dir]) runs, then after docs generate main(["docs", "serve", "--project-dir", dir, "--port", "9001", "--open"])
Then the first returns 3 printing "no docs found: run dmt docs generate"; the second calls run with port 9001, host 127.0.0.1 and open_browser True
```
