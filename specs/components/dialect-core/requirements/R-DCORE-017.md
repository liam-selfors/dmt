# R-DCORE-017

**R-DCORE-017** — When two `tables` rows given to `build_catalog` have the same `relation_key` but different spellings (PostgreSQL's `"Customer"` and `customer`), it MUST raise `ValueError` with the message `tables <spelling>, <spelling>[, ...] differ only in case; dmt can't manage them`, listing each as `<schema>.<name>` with names the platform would fold differently in double quotes, in sorted order. Tables are matched by `relation_key`, which ignores case, so dmt refuses rather than picking one (liam-selfors/dmt#81).
