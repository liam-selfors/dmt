# AC-FIX-009

Covers: R-FIX-010
Kind: generated-test

Database, `C`, `M`, modes, dialect and fixtures as in AC-FIX-003.

```gherkin
Given that database
When run_fixtures runs the fixtures
Then the run's summary is {"pass": 4, "fail": 2, "error": 1} and its status is "fail"

Given only the fixtures one_customer and good_order
When run_fixtures runs them
Then the summary is {"pass": 2, "fail": 0, "error": 0} and status is "pass"
```
