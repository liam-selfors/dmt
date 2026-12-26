# AC-REV-013

Covers: R-REV-011
Kind: generated-test

```gherkin
Given a catalog with table shop.t whose string columns are k, m and n, and these checks: ck_t_k_values "((k)::text <> 'a'::text)", CK_T_M_VALUES "((m)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))", ck_t_n_values "(n = ANY (ARRAY['a'::text, NULL::text]))" and chosen "(n = ANY (ARRAY['a'::text, 'b'::text]))"
When to_model_files is called
Then only m has accepted_values, ["a", "b"], and the checks are ck_t_k_values, ck_t_n_values and chosen, in that order, each with its expression as in the catalog
And checks named ck_t_n_values "((n)::text <> ALL ((ARRAY['a'::character varying])::text[]))", ck_t_n_values "(lower(n) = 'a'::text)", ck_t_n_values "(k = 'a'::text)" and ck_t_n_values "(n = 'abc'::character varying(2))", each alone on the table, stay checks
Given a catalog with table main.t whose string columns are k and "order", with the checks t_k_check "k IN ('new', 'vip')", t_k_check "k IN ('new')" and t_order_check "\"order\" IN ('x')"
When to_model_files is called with keep_constraint_names False
Then k has accepted_values ["new", "vip"] and "order" has ["x"], and checks is [{"expression": "k IN ('new')"}]
Given a catalog with table shop.o whose column status is a string with accepted_values ["new", "it's paid"], meta {"enum_type": "shop.order_status"} and default "'new'", not nullable, and which has the check ck_o_status_values "(status = ANY (ARRAY['new'::shop.order_status, 'it''s paid'::shop.order_status]))"
When to_model_files is called
Then the column is {"name": "status", "type": "string", "accepted_values": ["new", "it's paid"], "nullable": false, "default": "'new'"}, and there is no checks key
When that check's expression is instead "(status = 'new'::shop.order_status)"
Then the column is the same, and the check is written under checks
Given a table shop with 70 letters t as its name and a string column k, and a check whose name is the first 63 characters of ck_<that name>_k_values and whose expression is "(k = ANY (ARRAY['a'::text, 'b'::text]))"
When to_model_files is called
Then k has accepted_values ["a", "b"] and there is no checks key
```
