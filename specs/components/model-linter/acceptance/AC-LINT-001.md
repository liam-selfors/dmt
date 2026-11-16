# AC-LINT-001

Covers: R-LINT-001
Kind: generated-test

```gherkin
Given a manifest with entity orders (no primary key, description "", owner null, columns id bigint and email string described "") and config None
When lint is called
Then the findings are require-primary-key (error, column None), require-description (warn, column None) and pii-classification (warn, column "email") for entity.shop.orders, and nothing for require-owner
```
