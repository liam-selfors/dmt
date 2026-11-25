# R-ITASK-005

**R-ITASK-005** — `dmt dbt lineage` MUST compile, read the dbt manifest with `dbt-importer`, link it to the relation keys of the manifest's entities, and print for each entity with links, in unique-id order, `<entity name>: <n> source(s), <m> model(s)` (the entity's `name`, not its unique id) followed by one indented line per model id.
