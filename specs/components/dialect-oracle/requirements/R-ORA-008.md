# R-ORA-008

**R-ORA-008** — `column_definition` and `alter_column_default` MUST render the default of a column whose `default_sql` is true as its text exactly, without `render_default` (`dialect-core` R-DCORE-012, D16).
