# R-COMP-015

**R-COMP-015** — Every check expression MUST parse with `sqlglot.parse_one`; a parse failure MUST be `E216` with the one-line message `check <name> of <entity> is not valid SQL: <expression>`, the expression as written, without the parser's own text (which spans lines and carries terminal escape codes). Every column identifier in the parsed expression MUST name a column of the entity, else `E211`.
