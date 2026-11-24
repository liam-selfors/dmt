# AC-REG-003

Covers: R-REG-001
Kind: generated-test

Fake dialect modules are as in AC-REG-001, each also appending its slug to `<tmp>/loads.txt` when its module body runs. `<tmp>/gen/dialect-oracle/` holds the fake as a package (`dialect_oracle/__init__.py`); the others are flat modules. The test removes the fakes' module names from `sys.modules` before each scenario and restores `sys.modules` afterwards.

```gherkin
Given the fakes under <tmp>
When get_dialect("postgres", repo_root=<tmp>) is called twice and get_dialect("oracle", repo_root=<tmp>) once
Then the postgres results have quoting False, <tmp>/loads.txt lists dialect-postgres once and dialect-oracle once, and sys.modules["dialect_oracle"].__file__ resolves to <tmp>/gen/dialect-oracle/dialect_oracle/__init__.py
```

```gherkin
Given sys.modules["dialect_postgres"] holds a module loaded from a different file, other/dialect_postgres.py, whose dialect raises RuntimeError
When get_dialect("postgres", repo_root=<tmp>) is called
Then it returns the fake's result and sys.modules["dialect_postgres"].__file__ resolves to <tmp>/gen/dialect-postgres/dialect_postgres.py
```

```gherkin
Given an empty temp directory <empty> (no gen/ inside)
When get_dialect("duckdb", repo_root=<empty>) and get_dialect("duckdb") are called
Then both return a dialect whose name is "duckdb", loaded from the tool root's gen/dialect-duckdb (no path assertion: the tool root may be reached through symlinks)
```
