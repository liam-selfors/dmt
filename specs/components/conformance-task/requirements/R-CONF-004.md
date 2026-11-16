# R-CONF-004

**R-CONF-004** — `cleanup` MUST drop every reference table, the audit tables and the schema (`DROP SCHEMA <s>`; errors from that last statement ignored) unless `--keep`, which prints `kept schema <s>`.
