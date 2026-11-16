# Library

```
make_server(directory: str, *, host: str = "127.0.0.1", port: int = 8080) -> object
run(directory: str, *, host: str = "127.0.0.1", port: int = 8080, open_browser: bool = False) -> None
```

`make_server` returns a started-but-not-serving
`http.server.ThreadingHTTPServer` (call `serve_forever()`); `port` 0
picks a free port, readable from `server.server_address`. `run` serves
until interrupted (`KeyboardInterrupt` ends it cleanly).
