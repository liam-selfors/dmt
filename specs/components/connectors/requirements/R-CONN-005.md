# R-CONN-005

**R-CONN-005** — `begin`, `commit` and `rollback` MUST control one explicit transaction: the connection runs in autocommit mode outside `begin`…`commit`/`rollback`. For BigQuery, `begin` MUST be a no-op that records nothing and `commit`/`rollback` no-ops, since dmt never relies on BigQuery transactions.
