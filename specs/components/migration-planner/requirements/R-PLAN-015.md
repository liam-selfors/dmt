# R-PLAN-015

**R-PLAN-015** — When the dialect raises `UnsupportedOperation` while rendering the changes of a table that is being created or dropped (a column type the dialect does not have, for example), `plan` MUST go on with the other tables and then raise one `PlanError` holding `<relation key>: <error>` for each such table, next to any other message of R-PLAN-004 and R-PLAN-005. One raised by the diff itself MUST become a `PlanError` with its text.
