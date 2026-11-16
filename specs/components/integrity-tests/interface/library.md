# Library

```
build_tests(manifest: Manifest, modes: dict, dialect, *, select: list = None, include_native: bool = False, repo_root: str = None) -> list
run_tests(tests: list, connection, dialect, *, sample_size: int = 5) -> TestRun
```

`modes` maps entity unique id to its resolved modes (as in
`migration-planner`'s `Plan.enforcement`). `build_tests` returns
`IntegrityTest`s; `dialect` is bound to `manifest` by `build_tests`.
