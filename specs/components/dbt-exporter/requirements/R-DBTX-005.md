# R-DBTX-005

**R-DBTX-005** — The text of every YAML file `export` returns MUST be written with the glossary's template escaping, applied to the whole text once it is serialized as YAML (escaping each value before serializing does not work, because YAML quoting would change the escape itself), so that dbt, which renders these files with Jinja, reads the model's text literally. The staging `.sql` files are unchanged: their only Jinja is the `source()` call dmt writes, with names that cannot hold `{`.
