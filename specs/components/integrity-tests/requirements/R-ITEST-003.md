# R-ITEST-003

**R-ITEST-003** — `run_tests` MUST run `dialect.count_query(test.sql)` for each test; a count of 0 is `pass`; a positive count is `fail` with `failures` = the count, `sample` = the rows of `dialect.limit_query(test.sql, sample_size)` and `message` `<failures> violating rows`; any exception is `error` with the exception text as `message`.
