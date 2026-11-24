# AC-ORA-009

Covers: R-ORA-003
Kind: generated-test

`d` is `dialect()`. Node `o` is `orders` in schema `core`.

```gherkin
Given d
When the renderers below are called
Then limit_query("SELECT 1", 5) is "SELECT * FROM (SELECT 1) dmt_s FETCH FIRST 5 ROWS ONLY"
And render_default("true") is "1", render_default("false") is "0" and render_default("CURRENT_DATE") is "CURRENT_DATE"
And grant(o, {"privilege": "all", "to": ["analyst"]}) is ["GRANT ALL PRIVILEGES ON core.orders TO analyst"]
And grant(o, {"privilege": "select", "to": ["analyst", "bi"]}) is ["GRANT SELECT ON core.orders TO analyst", "GRANT SELECT ON core.orders TO bi"]
And revoke(o, {"privilege": "select", "to": ["bi"]}) is ["REVOKE SELECT ON core.orders FROM bi"]
```
