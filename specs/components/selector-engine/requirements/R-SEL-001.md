# R-SEL-001

**R-SEL-001** — `select` MUST return every node of the manifest when `select` is `None` or empty, minus the exclusion. Otherwise it MUST return the union, over all terms of all `select` elements, of each term's result, where a term's result is the intersection of its atoms' results, per `interface/data/SelectorSyntax.md`.
