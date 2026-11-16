# R-CONN-004

**R-CONN-004** — `query` MUST return a list of dicts whose keys are the lower-cased result column names and whose values are the driver's values; `execute` returns `None`. A driver error MUST raise `QueryError` with `sql` and the redacted driver message.
