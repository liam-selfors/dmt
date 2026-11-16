# AC-LOG-004

Covers: R-LOG-004
Kind: generated-test

```gherkin
Given configure(fmt="text", level="warn", stream=buf, log_path=<tmp>/logs/dmt.log)
When log("debug", "a", "one") and log("warn", "b", "two") are called
Then buf holds only the "two" line, and the file holds two JSON lines with events "a" and "b"
```
