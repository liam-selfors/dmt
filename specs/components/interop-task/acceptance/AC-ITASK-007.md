# AC-ITASK-007

Covers: R-ITASK-003
Kind: generated-test

```gherkin
Given a minimal project "shop" as the working directory, a.sql holding CREATE TABLE "Customer" (id BIGINT PRIMARY KEY); and CREATE TABLE Thing (id INT); and b.sql holding CREATE TABLE Thing (id INT, x INT);
When main(["import", "ddl", "--project-dir", dir, "--dialect", "snowflake", "--out", "s", "a.sql"]) runs, then main(["import", "ddl", "--project-dir", dir, "--dialect", "postgres", "--out", "p", "a.sql", "b.sql"])
Then the first writes exactly s/public/customer.yml and s/public/thing.yml; the second returns 0, writes exactly p/public/Customer.yml and p/public/Thing.yml (entity Thing with columns id and x), prints "Imported 2 table(s)" and writes "warning: table public.thing is defined again in b.sql; the later definition replaces the earlier one"
```
