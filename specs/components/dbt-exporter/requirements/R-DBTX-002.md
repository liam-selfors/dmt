# R-DBTX-002

**R-DBTX-002** — Column and table data tests MUST be derived exactly as `interface/data/DbtFiles.md` lists; a multi-column foreign key produces no test; multi-column keys produce `dbt_utils.unique_combination_of_columns` only when `dbt_utils` is true.
