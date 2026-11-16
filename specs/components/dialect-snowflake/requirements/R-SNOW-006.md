# R-SNOW-006

**R-SNOW-006** — `build_catalog` MUST accept rows whose schema, table, column and constraint names are upper case and whose `is_nullable`/`is_identity` are `YES`/`NO`, producing relation keys and column names as Snowflake reported them (callers compare case-insensitively).
