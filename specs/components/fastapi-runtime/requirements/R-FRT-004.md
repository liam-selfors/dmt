# R-FRT-004

**R-FRT-004** — On PostgreSQL, a route with `write` false MUST run read-only at `REPEATABLE READ`; one with `write` and no `lock` at `SERIALIZABLE`; and one with a `lock` at `READ COMMITTED`, its first statements setting `lock_timeout` for this transaction only and then `LOCK TABLE <table> IN SHARE ROW EXCLUSIVE MODE`, before anything is read. Every `write` transaction MUST have that `lock_timeout`, the Runtime's in milliseconds. These settings MUST NOT outlive the transaction on the pooled connection.
