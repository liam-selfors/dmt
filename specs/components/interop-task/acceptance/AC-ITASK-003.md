# AC-ITASK-003

Covers: R-ITASK-003
Kind: generated-test

```gherkin
Given a minimal project "shop" and a file schema.sql with CREATE TABLE customer and orders (orders has a foreign key to customer) and a CREATE VIEW
When main(["import", "ddl", "--project-dir", dir, "--dialect", "postgres", "--out", "models/ddl", "schema.sql"]) runs
Then it returns 0, prints a "warning:" line for the view, and writes models/ddl/public/customer.yml and models/ddl/public/orders.yml whose orders entity has a foreign key referencing ref('customer')
```
