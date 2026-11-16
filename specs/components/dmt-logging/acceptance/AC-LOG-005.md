# AC-LOG-005

Covers: R-LOG-005
Kind: generated-test

```gherkin
Given configure(fmt="json", stream=buf) and register_secret("abc"), register_secret("hunter22"), register_secret("hunter22-extended")
When log("info", "e", "pw is hunter22-extended and hunter22", detail="abc hunter22") is called
Then the written line contains neither "hunter22" nor "-extended", contains "pw is *** and ***",
  the detail field is "abc ***", and redact("x hunter22 y") returns "x *** y"
```
