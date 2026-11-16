# AC-LOG-006

Covers: R-LOG-006
Kind: generated-test

```gherkin
Given configure(fmt="json", stream=buf)
When log("info", "e", "m", Password="p1", creds={"user": "u", "nested": {"token": "t1"}}) is called
Then the line has Password "***", creds.user "u" and creds.nested.token "***"
```
