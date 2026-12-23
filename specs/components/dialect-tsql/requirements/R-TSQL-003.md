# R-TSQL-003

**R-TSQL-003** — The renderers of `interface/data/TSQLMapping.md` MUST override the base exactly as stated for every variant, except where a row names a variant. In `grant` and `revoke`, `<quoted role>` is always the role in brackets with each `]` doubled (`bi` → `[bi]`, `a]b` → `[a]]b]`), whatever the quoting setting, not `quote_identifier`'s output.
