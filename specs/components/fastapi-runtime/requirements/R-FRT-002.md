# R-FRT-002

**R-FRT-002** — After `work` returns, `run` MUST validate the value with `returns.validate_python` and encode it with `returns.dump_json(<validated>, by_alias=True, exclude_unset=True)`, then commit, and only then return a response with that JSON and the route's `status`. Without `returns`, `work` MUST return `None`, and the answer is 204 with an empty body. A value that fails validation, or a value other than `None` without `returns`, MUST roll back and answer 500 `internal_error`. An error raised by the commit itself is handled like one raised by `work`.
