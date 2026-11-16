# T-SQL Dialect — Non-Functional Constraints

- **Pure.** No I/O. Verified without a server: exact SQL text, `sqlglot`
  parsing (`read="tsql"`) with the exceptions `requirements/` names, and
  `build_catalog` over recorded rows.
- **Supported targets:** SQL Server 2017 and later, Azure SQL Database,
  Azure Synapse dedicated SQL pools, Fabric Warehouse.
