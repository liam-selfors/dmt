# R-DTASK-012

**R-DTASK-012** — The preflight MUST print, for each failing test, `Preflight: <failures> existing rows violate <constraint> on <relation key>` followed by one line `  <row>` per sample row (the row dict as `json.dumps` with `default=str`); for each erroring test `Preflight: could not check <constraint> on <relation key>: <message>` (an error is reported but is not a violation, since the check may need a column the plan has not created yet); and finally `Preflight: <c> constraint(s) checked, <v> violated`. It finds violations when any test fails.
