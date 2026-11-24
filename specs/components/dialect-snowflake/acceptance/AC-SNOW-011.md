# AC-SNOW-011

Covers: R-SNOW-001
Kind: generated-test

`real` is the `gen` directory above this component's module. `R` is a temp directory whose `gen/` holds a symlink to every directory of `real` except `dialect-core`, plus `gen/dialect-core/dialect_core.py`, a byte copy of the real module; `P` is the same but with the copy at `gen/dialect-core/dialect_core/__init__.py`. The test removes `dialect_core` from `sys.modules` before each scenario and restores it afterwards.

```gherkin
Given R
When dialect(repo_root=R) is called twice
Then both results are instances of sys.modules["dialect_core"].BaseDialect, whose __file__ resolves to R/gen/dialect-core/dialect_core.py, and that module object is the same after both calls
```

```gherkin
Given P
When dialect(repo_root=P) is called
Then the result is an instance of sys.modules["dialect_core"].BaseDialect, whose __file__ resolves to P/gen/dialect-core/dialect_core/__init__.py
```
