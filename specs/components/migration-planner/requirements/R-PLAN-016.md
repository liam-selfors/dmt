# R-PLAN-016

**R-PLAN-016** — A `rebuild_table` change that replaces a table's changes (R-PLAN-005) and loses nothing by R-PLAN-022 MUST be classified `safe`, on the change and on every step it renders, when copying the rows can neither lose data nor be refused by an existing row: at least one replaced change is an `add_constraint` whose `detail` has `widens`, an `add_column` of a column with `identity: true` (whose rows the rebuild numbers from the column's sequence, liam-selfors/dmt#48), or a `drop_constraint` of kind `foreign_key` (dropping a foreign key is `safe` where the database can drop one, and a rebuild that only does that copies every row unchanged, D15), and every replaced change is one of
- an `add_constraint` whose `detail` has `widens`;
- a `drop_constraint` whose `detail.name` is the `widens` of one of those, or whose `constraint_kind` is `foreign_key`;
- an `add_column` whose `detail.requires_empty_table` is false, or of a column that has `identity: true` in the desired node (such a column is required with no default, so `requires_empty_table` may be true, but the rebuild fills it from the sequence);
- an `alter_table_comment` or an `alter_column_comment`.

Every other rebuild stays `destructive`, including one the diff itself asks for. The classification is the only thing that differs: SQL, reasons, description and the rebuild warning are those of R-PLAN-005, and such a plan's `has_destructive` is false when nothing else in it is destructive.
