# AC-INIT-006

Covers: R-INIT-004
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs ["init", "--help"] and ["init", "-h"] (no NAME given)
Then each returns 0 (never 3), writes no file, and each stdout, with every run of whitespace made one space, contains the Help text of `NAME`, `--adapter` and `--dir`
```
