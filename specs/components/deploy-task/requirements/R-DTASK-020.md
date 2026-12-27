# R-DTASK-020

**R-DTASK-020** — When `dmt apply` meets a database error, either as the error message of a step that fails or as an error that `deploy-executor` `apply` raises before or between steps (such as creating the audit schema, R-EXEC-002), it MUST print after the error, to stdout, a line that names the missing right when the message contains (in any case):

- `permission denied for database`: `the role needs the CREATE right on database <database> to create a schema: an administrator can run GRANT CREATE ON DATABASE <database> TO <role>, or create the schema first, after which dmt leaves it alone`;
- `permission denied for schema <schema>`: `the role needs CREATE and USAGE on schema <schema>: an administrator can run GRANT CREATE, USAGE ON SCHEMA <schema> TO <role>`, with `<schema>` the name the message gives (without the quotes PostgreSQL may put around it).

`<database>` is the target's `database` and `<role>` its credentials' `user`, each written as the literal `<database>` or `<role>` when it isn't set. Each name MUST be written so that the line can be run as given: with `dialect.quote_identifier`, and in double quotes, doubling any `"` in it, whenever `dialect.fold_identifier(name)` differs from the name (so `my-db` becomes `"my-db"` and `App` becomes `"App"`). An error raised by `apply` is still re-raised after the line, so the exit code is unchanged (D19).
