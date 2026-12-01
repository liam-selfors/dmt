# AC-CTASK-001

Covers: R-CTASK-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with one valid model file and a duckdb profile in the project directory
When main is called with ["compile", "--project-dir", dir], ["compile", "--project-dir=" + dir], ["compile", "--project-dir"], ["compile", "--bogus"], ["frobnicate"], [], ["compile", "--vars", "[1"], and ["compile", "-h"]
Then the first two return 0, the next five return 3 with a message on stderr, and the last returns 0 printing usage
When main is called with ["--he"], [v, "--he"] for each v of parse, compile, ls, lint, deps, clean and schema, ["ls", "--project-dir", dir, "--outp", "id"] and ["lint", "--project-dir", dir, "--state", dir]
Then each returns 3 with a message on stderr
```
