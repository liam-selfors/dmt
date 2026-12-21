# AC-ITEST-004

Covers: R-ITEST-004
Kind: generated-test

```gherkin
Given results pass, fail, error
When the TestRun is built
Then summary is {"pass": 1, "fail": 1, "error": 1} and status is fail
Given results pass, pass
Then summary is {"pass": 2, "fail": 0, "error": 0} and status is pass
Given results pass, fail
Then summary is {"pass": 1, "fail": 1, "error": 0} and status is fail
Given results pass, error
Then summary is {"pass": 1, "fail": 0, "error": 1} and status is fail
```
