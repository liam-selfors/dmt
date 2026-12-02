# AC-DOCT-011

Covers: R-DOCT-006
Kind: generated-test

```gherkin
Given that three-entity project (customer, orders references customer, line references orders) and main(["erd", "export", "--project-dir", dir, "--format", "mermaid", "--out", <dir>/erd.mmd]) run once
When the same command runs with "--check"
Then it returns 0, prints "<dir>/erd.mmd is up to date", and erd.mmd's modification time and content are unchanged

Given that erd.mmd, then a nullable column note (string) added to customer in its model file
When the command runs with "--check"
Then it returns 1, stdout starts with "--- <dir>/erd.mmd\n+++ <dir>/erd.mmd (expected)\n" and has a line "+    string note", stderr contains "<dir>/erd.mmd is out of date: run dmt erd export without --check", and erd.mmd is unchanged

Given that project with no erd.mmd
When the command runs with "--check"
Then it returns 1 and erd.mmd still does not exist

Given that project
When main(["erd", "export", "--project-dir", dir, "--format", "mermaid", "--check"]) runs
Then it returns 3 and stderr contains "--check needs --out"
```
