# `RunResults` (`target/run_results.json`)

```json
{"metadata": {"…": "manifest-types new_metadata()"}, "command": "apply",
 "status": "success", "elapsed_seconds": 1.25,
 "results": [{"index": 1, "kind": "create_table", "unique_id": "…",
              "status": "success", "message": "", "duration_ms": 12, "sql": "…"}]}
```

For `test`, each result is a `TestResult` of `integrity-tests` as a dict.
`status` is `success`, `partial`, `error`, `refused` or `not_converged` for apply;
`pass` or `fail` for test. For `test --fixtures`, each result is a
`constraint-fixtures` `FixtureResult` as a dict and `status` is the
`FixtureRun`'s.
