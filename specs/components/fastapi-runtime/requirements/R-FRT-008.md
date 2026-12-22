# R-FRT-008

**R-FRT-008** — The same errors of DuckDB, which carry neither an SQLSTATE nor a constraint name, MUST be answered by exception class and message: a duplicate key 409 `conflict`; a foreign key error 409 `in_use` when the message says the key is still referenced, else 422 `unknown_reference`; a not-null or check error 422 `check_failed`; a conversion or out-of-range error 422 `invalid_field`; and any other constraint error 409 `conflict`.
