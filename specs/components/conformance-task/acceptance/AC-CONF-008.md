# AC-CONF-008

Covers: R-CONF-001
Kind: generated-test

```gherkin
Given a minimal project "shop" whose duckdb profile has only target "dev"
When main(["conformance", "--project-dir", dir, "--target", "nope"]) runs, and main runs on a project whose postgres target points at port 1 of 127.0.0.1
Then the first returns 3 and the second 4, and each writes a stderr line starting "error: " that is followed by a non-empty message
```
