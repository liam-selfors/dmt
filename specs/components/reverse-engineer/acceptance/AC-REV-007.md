# AC-REV-007

Covers: R-REV-007
Kind: generated-test

```gherkin
Given files {"core/a.yml": "x", "core/b.yml": "y"} and an out dir where core/b.yml exists
When write_model_files is called, then with overwrite True
Then the first raises ReverseEngineerError naming core/b.yml and core/a.yml was not written; the second writes both and returns their sorted paths
```
