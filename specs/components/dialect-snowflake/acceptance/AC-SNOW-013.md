# AC-SNOW-013

Covers: R-SNOW-009, R-SNOW-004
Kind: generated-test

```gherkin
Given dialect(), node p = core.t (column amount bigint, check ck_t_amount "amount >= 0", unique key uq_t [amount]) with physical {"snowflake": {"pipe_loaded": true}}, and node q the same without physical options
When add_constraint(p, "check", ck_t_amount, "native"), drop_constraint(p, "check", "ck_t_amount") and rebuild_table(q, p, {"ck_t_amount": "native"}) are called; then add_constraint(p, "unique", uq_t, "informational"), drop_constraint(q, "check", "ck_t_amount") and validate_physical({"pipe_loaded": true}) and validate_physical({"pipe_loaded": "yes"})
Then each of the first three raises UnsupportedOperation whose message contains "core.t is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded)" and "enforcement: test"; then the unique key gives ["ALTER TABLE core.t ADD CONSTRAINT uq_t UNIQUE (amount) NOT ENFORCED"], the drop gives ["ALTER TABLE core.t DROP CONSTRAINT ck_t_amount"], validate_physical gives [] and then exactly one message naming pipe_loaded; and the first statement of create_table(p, {"ck_t_amount": "native"}) ends with ")" (pipe_loaded renders nothing)
```
