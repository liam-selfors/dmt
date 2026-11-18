# R-DBTX-002

**R-DBTX-002** — Column and table data tests MUST be derived exactly as `interface/data/DbtFiles.md` lists; a multi-column foreign key produces no test; multi-column keys produce `dbt_utils.unique_combination_of_columns` only when `dbt_utils` is true. A column with no `nullable` key is nullable (the `manifest-types` default) and gets no `not_null` test. A foreign key whose `ref_unique_id` is not an `entity` node of the manifest (for example a `source`) produces no `relationships` test, because the exported files define no source for it.
