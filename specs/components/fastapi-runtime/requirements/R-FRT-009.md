# R-FRT-009

**R-FRT-009** — `signed_in` and `anyone` MUST depend on `current_user` and return its value; `signed_in` MUST raise for `None`, before the request's own values are reported as invalid, so that the app answers 401 `not_signed_in`. A Runtime without `current_user` MUST return `None` from `anyone`. A key of `None` is the only one that means nobody: `0` and `""` are keys.
