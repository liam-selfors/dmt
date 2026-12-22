# AC-CLI-002

Covers: R-CLI-002
Kind: generated-test

```gherkin
Given any tool root, and a copy of the file of the module under test (wherever the test runs) at <tmp>/gen/dmt-cli/ with <tmp>/pyproject.toml declaring [project] name "biform-dmt" and version "9.9.9a1", loaded under its own module name
When the copy's main is called with ["--version"], ["-V"], [], ["help"], ["--help"], ["-h"], ["frobnicate"] and ["--nope"]
Then the first two print "dmt 9.9.9a1" and return 0, the next four print the usage line and a line for every verb of verbs() and return 0, and the last two return 3 printing "dmt: unknown verb"
And after the copy has printed "dmt 9.9.9a1", changing <tmp>/pyproject.toml to version "9.9.9a2" leaves ["--version"] printing "dmt 9.9.9a1" (#59)
And the text of the module under test has no match for the regular expression "\d+\.\d+\.\d+(a|b|rc)\d+"
```
