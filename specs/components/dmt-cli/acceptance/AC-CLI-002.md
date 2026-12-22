# AC-CLI-002

Covers: R-CLI-002
Kind: generated-test

```gherkin
Given any tool root
When main is called with ["--version"], ["-V"], [], ["help"], ["--help"], ["-h"], ["frobnicate"] and ["--nope"]
Then the first two print "dmt " and the [project] version of this repository's pyproject.toml (read by the test with tomllib) and return 0, the next four print the usage line and a line for every verb of verbs() and return 0, and the last two return 3 printing "dmt: unknown verb"
And a copy of the module file at <tmp>/gen/dmt-cli/ with <tmp>/pyproject.toml declaring [project] name "biform-dmt" and version "9.9.9a1", loaded under its own module name, prints "dmt 9.9.9a1" for ["--version"], and the repository module's text does not contain the repository's version
```
