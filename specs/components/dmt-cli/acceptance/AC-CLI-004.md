# AC-CLI-004

Covers: R-CLI-001
Kind: generated-test

`root` is a temp directory. `root/gen/dmt-cli/dmt_cli.py` is a byte copy of this component's module, loaded by file path under a fresh module name. `root/gen/compile-task/compile_task.py` appends one line to `root/loads.txt` when its module body runs, and its `main(argv, repo_root)` records `repo_root` and returns 0. The test removes `compile_task` from `sys.modules` before each scenario.

```gherkin
Given the copied module
When its main(["compile"]) is called with no tool_root
Then it returns 0 and the recorded repo_root is root
```

```gherkin
Given the copied module
When its main(["compile"], tool_root=root) is called twice
Then root/loads.txt has exactly one line and sys.modules["compile_task"].__file__ resolves to root/gen/compile-task/compile_task.py
```

```gherkin
Given sys.modules["compile_task"] holds a module loaded from a different file, other/compile_task.py, whose main returns 9
When the copied module's main(["compile"], tool_root=root) is called
Then it returns 0, root/loads.txt has exactly one line, and sys.modules["compile_task"].__file__ resolves to root/gen/compile-task/compile_task.py
```
