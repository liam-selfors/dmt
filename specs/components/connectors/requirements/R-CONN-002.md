# R-CONN-002

**R-CONN-002** — A driver error while connecting MUST be retried up to `connect_retries` more times with 1 s, 2 s, 4 s … waits, then raise `ConnectionFailed` with the driver's message passed through `dmt-logging`'s `redact`.
