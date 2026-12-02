# R-CONN-009

**R-CONN-009** — `connect` MUST validate and apply the target's `lock_timeout` and `statement_timeout` keys exactly as the Session timeouts paragraph of `interface/data/DriverCalls.md` states, so that every statement dmt runs on the connection, including each apply step, waits at most that long for a lock or for completion where the platform supports it.
