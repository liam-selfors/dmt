# AC-CONN-009

Covers: R-CONN-008
Kind: generated-test

Fakes as in AC-CONN-008; `database` is `db1`, `connect_timeout` 9.

```gherkin
Given sqlserver credentials {"server": "s", "user": "u", "password": "p"}
When connect(target) is called
Then pyodbc.connect receives ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=s,1433;DATABASE=db1;Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",) with {"timeout": 9}

Given fabric credentials {"server": "f", "port": 1444, "encrypt": false, "trust_cert": true, "authentication": "ActiveDirectoryServicePrincipal", "client_id": "c", "client_secret": "k", "tenant_id": "t"}
When connect(target) is called
Then the connection string is "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;Encrypt=no;TrustServerCertificate=yes;Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k"

Given synapse credentials {"server": "y", "authentication": "ActiveDirectoryDefault"}
When connect(target) is called
Then the connection string ends ";Authentication=ActiveDirectoryDefault" and contains no "UID="

Given duckdb credentials {"path": ":memory:", "extensions": ["json", "icu"]} with a fake duckdb module
When connect(target) is called
Then duckdb.connect receives {"database": ":memory:", "read_only": False} and the raw connection executes "INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu" in that order
```
