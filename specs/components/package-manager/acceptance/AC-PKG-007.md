# AC-PKG-007

Covers: R-PKG-005
Kind: generated-test

`pcfile` is `gen/project-config/project_config.py` (or its package `__init__.py`) under the tool root. `other/project_config.py` is a temp module whose `load_project` raises `RuntimeError`. Each scenario installs a minimal project "shop" whose packages.yml lists `local: ../a`, with "a" a minimal project; the test restores `sys.modules["project_config"]` afterwards.

```gherkin
Given sys.modules["project_config"] is a module loaded by file path from pcfile
When install is called
Then dmt_packages holds a and sys.modules["project_config"] is that same module object
```

```gherkin
Given sys.modules["project_config"] is other/project_config.py
When install is called
Then it succeeds, dmt_packages holds a, and sys.modules["project_config"].__file__ resolves to pcfile
```
