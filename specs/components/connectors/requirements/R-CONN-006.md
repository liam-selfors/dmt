# R-CONN-006

**R-CONN-006** — Every `execute` and `query` MUST log a `debug` event `sql.run` with fields `adapter`, `sql` and `duration_ms`, and a `debug` event `sql.error` (message the redacted driver error) on failure, through `dmt-logging`; a failure is not logged above `debug`, because the caller decides whether it is an error (a probe of an absent audit table is not) and reports it.
