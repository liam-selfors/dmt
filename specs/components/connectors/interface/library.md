# Library

```
connect(target: TargetConfig, *, repo_root: str = None) -> Connection
driver_for(adapter_type: str) -> str
class Connection
class ConnectionFailed(Exception)
class QueryError(Exception)
```

`Connection` methods: `execute(sql, params=None) -> None`,
`query(sql, params=None) -> list` (of dicts keyed by lower-cased column
name), `begin()`, `commit()`, `rollback()`, `close()`; attribute
`adapter_type`; usable as a context manager that closes on exit.
`params` is a list bound to `?` placeholders in `sql`. `QueryError` has
attributes `sql` and `message`. `driver_for` returns the pip package
name of an adapter's driver.
