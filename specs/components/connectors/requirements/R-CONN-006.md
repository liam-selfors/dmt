# R-CONN-006

**R-CONN-006** — Every `execute` and `query` MUST log a `debug` event `sql.run` with fields `adapter`, `sql` and `duration_ms`, and a `warn` event `sql.error` on failure, through `dmt-logging`.
