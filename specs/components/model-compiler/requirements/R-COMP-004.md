# R-COMP-004

**R-COMP-004** — A column with `domain: d` MUST take the domain's `type`, `nullable`, `description`, `classification`, `tags` and `accepted_values` for every key the column itself does not set, and each domain check expression, with `{column}` replaced by the column name, MUST become an entity check named `ck_<entity>_<column>_<n>` (n from 1). `d` resolves in the column's own package; `<package>.<domain>` resolves in that package. An unknown domain MUST be `E203`.
