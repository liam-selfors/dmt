# AC-REV-010

Covers: R-REV-009
Kind: generated-test

```gherkin
Given a catalog with table nodes shop.customer, and shop.Orders and shop.orders whose meta case_clash is ['shop."Orders"', 'shop.orders']
When to_model_files and skipped_tables run on it
Then to_model_files returns only the file for customer, and skipped_tables returns ['tables shop."Orders", shop.orders differ only in case; dmt can\'t manage them, so neither was imported']
```
