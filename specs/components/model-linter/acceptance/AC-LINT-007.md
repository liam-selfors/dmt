# AC-LINT-007

Covers: R-LINT-003
Kind: generated-test

```gherkin
Given an entity "Order" without a description or a primary key
When lint is called with {"rules": {"naming-convention": false, "require-description": {"severity": false}}}
Then there is no naming-convention and no require-description finding, and there is a require-primary-key finding
And {"rules": {"naming-convention": true}} and {"rules": {"naming-convention": {"severity": true}}} each raise LintConfigError naming naming-convention
```
