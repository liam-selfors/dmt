# Library

```
configure(*, fmt: str = None, level: str = "info", stream = None, log_path: str = None) -> None
log(level: str, event: str, msg: str, **fields) -> None
register_secret(value: str) -> None
redact(text: str) -> str
invocation_id() -> str
reset() -> None
```

State is module-global: one configuration and one secret set per
process. `stream` defaults to `sys.stderr` when `None`. `level` and the
`level` argument of `log` are one of `debug`, `info`, `warn`, `error`.
`reset()` restores the unconfigured state (text format, level `info`,
stream `sys.stderr`, no file, no secrets, a new invocation id); it exists
for tests and for long-running servers that serve several invocations.
