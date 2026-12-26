# R-DTASK-020

**R-DTASK-020** — When the step that fails during `dmt apply` has an error message that contains `permission denied for database` (in any case), the error MUST be followed by the line `the role needs the CREATE right on database <database> to create a schema: an administrator can run GRANT CREATE ON DATABASE <database> TO <role>, or create the schema first, after which dmt leaves it alone`, with `<database>` the target's `database` and `<role>` its credentials' `user`, each written as the literal `<database>` or `<role>` when it isn't set (D19).
