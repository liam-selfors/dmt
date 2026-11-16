# R-DCORE-007

**R-DCORE-007** — Every renderer that is not supported by the capabilities (e.g. `create_index` when `indexes` is false, `comment_*` when `comments` is false, `grant` when `grants` is false) MUST return `[]`, except `rename_column`, `rename_table` and `alter_column_type`, which MUST raise `UnsupportedOperation` when their capability is false, `add_constraint`, which MUST raise it when `alter_add[kind]` is false, and `drop_constraint`, which MUST raise it when `drop_constraint` is false.
