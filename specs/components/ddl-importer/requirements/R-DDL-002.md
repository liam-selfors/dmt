# R-DDL-002

**R-DDL-002** — `ALTER TABLE ... ADD [CONSTRAINT n] PRIMARY KEY|UNIQUE|FOREIGN KEY|CHECK`, `CREATE [UNIQUE] INDEX n ON t (cols)`, and `COMMENT ON TABLE|COLUMN ... IS '...'` MUST be applied to the table they name when it was created earlier in the text; otherwise they add a warning `<statement kind> for unknown table <name>`.
