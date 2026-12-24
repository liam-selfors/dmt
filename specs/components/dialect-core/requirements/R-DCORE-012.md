# R-DCORE-012

**R-DCORE-012** — Every dialect's `column_definition` and `alter_column_default`, including the overrides of `dialect-tsql` and `dialect-oracle`, MUST render the default of a column whose `default_sql` is true as its `default` text exactly, never through `render_default`, so `{sql: "true"}` stays `true` and `{sql: "now()"}` stays `now()` (D16). A column without `default_sql`, or with it false, renders as before.
