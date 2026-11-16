# AC-PG-008

Covers: R-PG-007
Kind: generated-test

```gherkin
Given a live server and a schema containing an ordinary table and a view, where the table has a dropped column and a primary key
When introspection_queries for that schema (given in upper case) runs
Then tables lists only the table, columns omits the dropped column, and indexes omits the primary key index
```
