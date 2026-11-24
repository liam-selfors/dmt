# AC-CLI-003

Covers: R-CLI-003
Kind: generated-test

```gherkin
Given a tool root `root` without gen/docs-task
When main(["docs", "generate"], tool_root=root) is called
Then it returns 3 and stderr contains "dmt: cannot load docs-task: no module docs_task in " followed by the path root/gen/docs-task
```
