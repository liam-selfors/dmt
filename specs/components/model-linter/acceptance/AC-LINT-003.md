# AC-LINT-003

Covers: R-LINT-003
Kind: generated-test

```gherkin
Given configs {"rules": {"made-up": "warn"}}, {"rules": {"max-columns": "loud"}}, {"rules": {"max-columns": {"severity": "warn", "limit": 3}}}, {"rules": {"naming-convention": {"case": "kebab"}}}, {"rules": {"max-columns": {"max": 0}}}, {"other": 1}
When lint is called with each
Then each raises LintConfigError
```
