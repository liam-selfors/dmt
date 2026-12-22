# AC-XTASK-004

Covers: R-XTASK-004
Kind: generated-test

```gherkin
Given the project exported to shop_api
When main runs with --check; again after a line was added to routes.py and old.py starting with FIRST_LINE was created; and again for an --out that does not exist
Then the exit codes are 0, 1 and 1; the first prints "the API package is up to date"; the second prints a diff that removes that line, "routes.py is out of date" and "old.py is no longer generated" with their paths, and leaves both files as they were; and the third creates no directory
```
