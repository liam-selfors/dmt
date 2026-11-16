# AC-LOG-003

Covers: R-LOG-003
Kind: generated-test

```gherkin
Given configure(fmt="text", stream=buf)
When log("info", "e", "hello") and log("error", "e", "boom") are called
Then buf holds two lines matching "^\d\d:\d\d:\d\d  hello$" and "^\d\d:\d\d:\d\d  ERROR: boom$"
```
