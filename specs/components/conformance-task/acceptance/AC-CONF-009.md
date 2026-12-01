# AC-CONF-009

Covers: R-CONF-006
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs ["conformance", "--help"] and ["conformance", "-h"]
Then each returns 0 (never 3), and each stdout, with every run of whitespace made one space, contains the Help text of `--project-dir` and of `--keep`
```
