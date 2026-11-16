# R-DTASK-002

**R-DTASK-002** — `dmt debug` MUST print the dmt version, project name and directory, the profiles directory found, the selected profile and target name, and the target's type, schema, database and credential keys with every secret key's value shown as `***`, then connect with `connectors` and run `SELECT 1` (`SELECT 1 FROM DUAL` for oracle), printing `Connection test: OK` and returning 0, or `Connection test: FAILED <message>` and returning 4.
