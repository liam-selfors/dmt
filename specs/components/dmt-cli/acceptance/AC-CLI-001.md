# AC-CLI-001

Covers: R-CLI-001
Kind: generated-test

```gherkin
Given a temp tool root with gen/compile-task/compile_task.py whose main records (argv, repo_root) and returns 7, and gen/dmt-init/dmt_init/__init__.py whose main returns None
When main(["compile", "--x"], tool_root=root) and main(["init", "a"], tool_root=root) are called
Then they return 7 and 0, and the recorded call was (["compile", "--x"], root)
And with gen/export-task/export_task.py whose main returns 5, main(["export", "fastapi"], tool_root=root) returns 5
```
