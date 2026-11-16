# Library

```
main(argv: list, *, repo_root: str = None) -> int
scaffold(name: str, directory: str, adapter: str = "duckdb") -> list
```

`scaffold` returns the created file paths (relative, sorted) and skips
files that exist.
