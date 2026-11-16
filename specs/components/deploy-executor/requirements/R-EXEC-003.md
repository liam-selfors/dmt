# R-EXEC-003

**R-EXEC-003** — The lock protocol MUST be: when `break_lock`, first delete every lock row with this lock name. Then insert a row (lock name, `invocation_id` from `dmt-logging`, holder, current UTC time); select the rows with this lock name ordered by `acquired_at`, then `invocation_id`; if the first is not this invocation's, delete this invocation's row and raise `LockHeld` with the first row's holder and acquired time.
