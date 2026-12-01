# AC-CTASK-005

Covers: R-CTASK-005
Kind: generated-test

```gherkin
Given a minimal project "shop" with models/a.yml valid and models/b.yml whose entity column has nullable "yes"
When main(["parse", "--project-dir", dir]) runs
Then it returns 1 and stdout contains "models/b.yml:" and "E102" and "Parsed 2 model file(s)"
When models/b.yml is removed and main(["parse", "--project-dir", dir]) runs again
Then it returns 0, stdout contains "Parsed 1 model file(s)" and no "E102"
```
