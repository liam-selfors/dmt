# AC-FRT-005

Covers: R-FRT-005
Kind: generated-test

```gherkin
Given the duckdb database, the runtime with lock_timeout 0.3, and a route with lock "orders" whose work can be made to wait for an event
When one thread's run is waiting in work and a second run of the route, a run of a route with lock "product" and a run of a route without a lock are called
Then the second answers 503 busy without calling work, and the other two answer 200; and after the event is set the first answers 200 and a new run of the route 200
And with 8 threads each running a locked route that reads product 2's stock and writes it back less one, 5 answer 200 and 3 are refused "sold_out" by the route when it is 0
```
