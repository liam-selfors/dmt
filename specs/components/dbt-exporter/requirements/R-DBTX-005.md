# R-DBTX-005

**R-DBTX-005** — Every string value of every YAML file `export` returns MUST be written with the glossary's template escaping, so that dbt, which renders these files with Jinja, reads the model's text literally. The staging `.sql` files are unchanged: their only Jinja is the `source()` call dmt writes, with names that cannot hold `{`.
