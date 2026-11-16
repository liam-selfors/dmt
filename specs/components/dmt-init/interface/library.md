# Library

```
main(argv: list, *, repo_root: str = None) -> int
scaffold(name: str, directory: str, adapter: str = "duckdb") -> list
```

`argv[0]` is the verb `init` (as `dmt-cli` passes it), so `NAME` is `argv[1]`.
`scaffold` returns the created file paths (relative, sorted) and skips
files that exist.
