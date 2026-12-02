# R-FIX-006

**R-FIX-006** — The outcome MUST be `rejected` when one of the fixture's own inserts raises; otherwise `caught` when at least one test of the second run has status `fail` and more `failures` than in the baseline (a test missing from the baseline or errored there counts 0), with `caught_by` those tests' names in test order; otherwise `accepted`. Tests with status `error` never make an outcome `caught`. The error text of a rejection is the first line of `str()` of the exception, stripped.
