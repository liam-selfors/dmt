# AC-XTASK-002

Covers: R-XTASK-002
Kind: generated-test

```gherkin
Given the project
When main exports to --out shop_api, then again, then after a column name string(20) was added to product, then with a misspelt column in the api section, then with the api section removed
Then the exit codes are 0, 0, 0, 1 and 3; the first wrote seven files under <project>/shop_api and printed each path; the second printed "the API package is up to date" and changed no modification time; the third printed models.py and tables.py but not runtime.py; the fourth printed the E402 with its line; the fifth "the project has no api section"; and the last two changed no file
And with quoting {identifier: true} in the project and the entity named Product, importing the written tables.py (not reading its text), TABLES["Product"].name is "Product", and without it "product"
```
