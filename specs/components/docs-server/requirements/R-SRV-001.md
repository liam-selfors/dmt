# R-SRV-001

**R-SRV-001** — `make_server` MUST serve files of `directory` for `GET` and `HEAD` with a correct `Content-Type` (`text/html; charset=utf-8` for `.html`, `application/json` for `.json`), `/` serving `index.html`, and `Cache-Control: no-store`.
