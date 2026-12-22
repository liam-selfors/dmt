# AC-FRT-004

Covers: R-FRT-004
Kind: generated-test

```gherkin
Given PostgreSQL and the runtime with lock_timeout 0.5 and engine_options {"pool_size": 1, "max_overflow": 0}
When routes return the settings transaction_isolation, transaction_read_only and lock_timeout: one without write, one with write, one with write and lock "orders", then one without write again
Then they give "repeatable read" and "on", "serializable", "off" and "500ms", "read committed", "off" and "500ms", and "repeatable read" with the server's default lock_timeout
And while another connection holds SHARE ROW EXCLUSIVE on orders, the locked route answers 503 busy in under 5 seconds without calling work, and after that connection rolls back it answers 200
And with 10 threads that each run, with their own of ten users, a route with lock "orders" that counts the orders of product 1 and inserts one or refuses "sold_out" when there is one, one answer is 200 and nine are 409
```
