# AC-FRT-011

Covers: R-FRT-011
Kind: generated-test

```gherkin
Given runtime_source() imported as a module
When Runtime is created with "sqlite:///x.db"; "mysql://bob@dbhost.example/d"; lock_timeout 0; time_zone "Mars/Base"; and "postgresql://nobody@localhost:1/none"
Then the first four raise ConfigurationError, the second's text without "bob" and "dbhost"; and the last raises nothing and its engine's driver is "psycopg"
And on DuckDB with a clock fixed at 2026-03-01T02:30Z and time_zone "America/New_York", a route returning ctx.now().isoformat() and ctx.today().isoformat() gives "2026-02-28T21:30:00-05:00" and "2026-02-28", ctx.settings is the very object given, and with a naive clock ctx.now() raises ValueError
```
