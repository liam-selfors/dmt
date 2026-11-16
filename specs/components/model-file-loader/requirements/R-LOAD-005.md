# R-LOAD-005

**R-LOAD-005** — A mapping that contains the same key twice, at any depth, MUST raise `LoadError` with the line of the second occurrence and message `duplicate key <key>`. An empty file or one whose content is only comments MUST yield `data` = `None` rather than an error.
