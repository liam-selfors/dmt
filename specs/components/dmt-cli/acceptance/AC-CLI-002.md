# AC-CLI-002

Covers: R-CLI-002
Kind: generated-test

```gherkin
Given any tool root
When main is called with ["--version"], ["-V"], [], ["help"], ["--help"], ["-h"], ["frobnicate"] and ["--nope"]
Then the first two print "dmt 0.1.0a6" and return 0, the next four print the usage line and a line for every verb of verbs() and return 0, and the last two return 3 printing "dmt: unknown verb"
```
