# AC-FRT-006

Covers: R-FRT-006
Kind: generated-test

```gherkin
Given each database, the runtime and a write route without a lock that reads the stock of product 2 and sets it to that value less one
When its work, on its first attempt only, lets another connection change and commit the same row between its read and its write
Then run answers 200, work was called twice with two different contexts, and the stock reflects both changes
And when the other connection does so on every attempt, work is called three times and the answer is 503 busy, with nothing logged at error level
And with engine_options {"pool_size": 1, "max_overflow": 0, "pool_timeout": 0.2} and the one connection checked out, run answers 503 busy
```
