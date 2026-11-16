# Constraint enforcement by platform

How dmt upholds each constraint kind when the constraint's `enforcement`
is `auto` (the default). Derived from each dialect's capability matrix
(`specs/components/dialect-*/interface/data/*Mapping.md`; DuckDB and
PostgreSQL in their requirements).

| Platform | Primary key | Unique | Foreign key | Check | NOT NULL |
| --- | --- | --- | --- | --- | --- |
| PostgreSQL | native | native | native | native | native |
| SQL Server / Azure SQL | native | native | native | native | native |
| Oracle | native | native | native (ON DELETE CASCADE / SET NULL only) | native | native |
| DuckDB | native | native | test (DuckDB cannot add or drop FKs later) | native | native |
| Databricks (Unity Catalog) | informational | test | informational | native (Delta CHECK) | native |
| Snowflake | informational (`NOT ENFORCED`, optional `RELY`) | informational | informational | test | native |
| Redshift | informational | informational | informational | test | native |
| BigQuery | informational (`NOT ENFORCED`) | test | informational (`NOT ENFORCED`) | test | native |
| Azure Synapse (dedicated) | informational (`NONCLUSTERED NOT ENFORCED`) | informational | test | test | native |
| Microsoft Fabric Warehouse | informational (`NOT ENFORCED`, added by ALTER) | informational | informational | test | native |

- **native**: the platform rejects violating rows.
- **informational**: declared to the platform (useful for optimizers,
  BI tools and catalogs) but not checked by it. `dmt test` checks it.
- **test**: not declared at all. `dmt test` checks it.

Override per constraint with `enforcement: native | informational |
test`. Requesting a mode the platform lacks is a compile error. Set
`defaults.strict_constraints: true` in `dmt_project.yml` to make any
`test`-only constraint a compile error. Accepted values become a check
(`ck_<entity>_<column>_values`) and follow the Check column.

Run `dmt test` after every load on platforms with informational or
test constraints: it is what makes referential integrity a guarantee
there.
