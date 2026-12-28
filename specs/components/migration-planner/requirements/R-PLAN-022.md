# R-PLAN-022

**R-PLAN-022** — A `rebuild_table` creates the table from the model, so it loses what the model doesn't hold. For every `rebuild_table` change in the plan, whether the diff asked for it or R-PLAN-005 made it, `plan` MUST work out what is lost from the catalog node:

- `the <kind> <name>` (such as `the index ix_lower`), for each entry of its `meta.unmodelled` (dialect-core `Unmodelled.md`) of a kind other than `table`, in list order, with the kind's `_` written as a space and `default of <column>` for the kind `default`, except a column, unique key, foreign key, check or index that the desired node has under the same name (ignoring case), a primary key when the desired node has one, and a default when the desired column has one;
- then `the enum type <meta.enum_type> of <column>`, for each column of the catalog node with `meta.enum_type` that the desired node also has, in column order, since the new table has a text column there.

When anything is lost, the change and all its steps MUST be `destructive`, never `safe` by R-PLAN-016, and the plan's warnings MUST get `rebuilding <relation key> loses <items joined by ", ">, which the model can't hold`, `<relation key>` being the desired node's, after the change's own `rebuilding <relation key>: <reason>` when it has one. When nothing is lost, the plan is unchanged (D21).
