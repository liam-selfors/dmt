# R-REV-009

**R-REV-009** — `to_model_files` MUST skip every catalog node with `meta.case_clash` (dialect-core R-DCORE-017), writing no file for any table of the group, and MUST still write the others. `skipped_tables(catalog)` MUST return one line per clash group, `tables <spellings joined by ", "> differ only in case; dmt can't manage them, so neither was imported`, in sorted order (liam-selfors/dmt#81).
