# AC-COMP-026

Covers: R-COMP-021
Kind: generated-test

```gherkin
Given a project shop whose models/shop.yml has the entity product (product_id bigint primary key, slug string(80) unique and not null) and whose models/api.yml has an api section with one public product resource at /products with the operation list
When compile_documents runs on its two documents
Then the result is ok, and api-types' api_from_dict of the manifest's api has one endpoint named list_product with columns ["product_id", "slug"]
And without api.yml the manifest's api is None
And with the column "colour" in the resource's columns, the result is not ok, has no manifest and exactly one diagnostic, an E402 with path "models/api.yml", node None and the line of "colour"
And with an api section in shop.yml as well (documents in the order api.yml, shop.yml), there is one E410 at models/shop.yml whose message contains "models/api.yml"
And with a column of product of an unknown type as well as "colour", only the E205 is reported
And with the api section in a document of the installed package "base" and none in the project, the result is ok with api None and one warning W411 containing "base"
```
