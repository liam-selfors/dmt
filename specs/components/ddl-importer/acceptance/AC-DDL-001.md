# AC-DDL-001

Covers: R-DDL-001
Kind: generated-test

```gherkin
Given postgres DDL "CREATE TABLE core.customer (id BIGSERIAL PRIMARY KEY, email VARCHAR(320) NOT NULL UNIQUE, status TEXT DEFAULT 'new');"
When import_ddl(text, "postgres") is called
Then the catalog has table.core.customer with columns id bigint identity True not nullable, email string(320) not nullable, status string default "'new'", primary key pk_customer [id] and unique key uq_customer_email [email]
```
