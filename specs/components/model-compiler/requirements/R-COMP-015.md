# R-COMP-015

**R-COMP-015** — Every check expression MUST parse with `sqlglot.parse_one`; a parse failure MUST be `E216`. Every column identifier in the parsed expression MUST name a column of the entity, else `E211`.
