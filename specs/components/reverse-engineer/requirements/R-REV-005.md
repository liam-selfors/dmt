# R-REV-005

**R-REV-005** — Two tables whose names fold to the same name, even in different schemas, MUST raise `ReverseEngineerError` listing them, since entity names are unique per package.
