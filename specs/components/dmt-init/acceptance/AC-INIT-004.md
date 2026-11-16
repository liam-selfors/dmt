# AC-INIT-004

Covers: R-INIT-003
Kind: generated-test

```gherkin
Given a directory that already holds README.md
When main(["init", "shop", "--dir", dir]) runs
Then it returns 0, prints "Skipped README.md (exists)" and "Created dmt_project.yml", and README.md is unchanged
```
