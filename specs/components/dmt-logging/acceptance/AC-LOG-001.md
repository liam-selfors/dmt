# AC-LOG-001

Covers: R-LOG-001
Kind: generated-test

```gherkin
Given the environment variable DMT_LOG_FORMAT is "json"
When configure() is called with no fmt and then configure(fmt="text") is called
Then after the first call log writes JSON lines and after the second it writes text lines;
  and configure(fmt="xml") raises ValueError
```
