# AC-DOCT-010

Covers: R-DOCT-005
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs ["docs", "--help"], ["docs", "generate", "--help"], ["docs", "serve", "--help"], ["erd", "export", "--help"] and ["erd", "export", "-h"]
Then each returns 0, and the stdout of each subcommand, with every run of whitespace made one space, contains the Help text of `--project-dir` and of each argument the Help table names for that subcommand
```
