# R-EXEC-008

**R-EXEC-008** — `apply` MUST log, through `dmt-logging` and with fields `index` and `kind`, a `debug` event `apply.step.start` when a step begins and then either an `info` event `apply.step.done` with the step's description as message, or an `info` event `apply.step.error` with message `step <index> failed: <error>`, so that at the default `info` level each step is reported once.
