# AC-DOCT-001

Covers: R-DOCT-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile
When main runs ["docs", "generate", "--project-dir", dir, "--target", "nope"] (whose stderr contains "nope"), [], ["erd"], ["docs"], ["erd", "export", "--project-dir", dir], ["erd", "export", "--project-dir", dir, "--format", "mermaid", "-s", "colour:red"], ["docs", "publish"], ["erd", "export", "--project-dir", dir, "--format", "png"], ["docs", "serve", "--project-dir", dir, "--port", "x"], ["docs", "generate", "--project-dir", dir, "--with-pl"], ["docs", "serve", "--project-dir", dir, "--po", "1"], ["erd", "export", "--project-dir", dir, "--form", "dot"], ["erd", "export", "--project-dir", dir, "--format"]
Then each returns 3
```
