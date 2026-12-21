# AC-FEXP-001

Covers: R-FEXP-001
Kind: generated-test

```gherkin
Given a duckdb manifest of a project shop with one entity product (product_id bigint primary key, slug string(80) unique) and the api of a public list of product at /products, and dialect-core's BaseDialect
When export is called twice and the files are written to a directory shop_api
Then both results are equal, their keys are the seven names in order, each text starts with FIRST_LINE and compiles, and none contains "import dmt"
And after the dialect's DDL ran on a DuckDB file, shop_api.create_app("duckdb:///<file>") serves GET /products as []
```
