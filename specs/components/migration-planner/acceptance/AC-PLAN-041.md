# AC-PLAN-041

Covers: R-PLAN-024
Kind: generated-test

The dialect is `dialect-core`'s `BaseDialect` and every mode is native. The catalog holds core.t with the columns id integer (not nullable), a integer (nullable), b string(10), c string(20) and d integer (not nullable), the primary key pk_t [id] and the unique index ix_t_d [d].

```gherkin
Given a manifest whose core.t has a not nullable, b string(20), c string(10), d nullable, the new nullable column e integer, the same primary key, the unique key uq_t_a [a], the foreign key fk_t_self [e] to core.t [id], the check ck_t_a "a > 0", the index ix_t_b [b], the unique indexes ux_t_c [c] and ux_t_d [D], and the description "T"; and the new entity core.n with the not nullable columns id and x (integer), the primary key pk_n [id], the check ck_n_x "x > 0" and the unique index ux_n_x [x]
When plan is called
Then can_be_refused is true for exactly six steps: the alter_column_type of c, the alter_column_nullable of a, the add_constraint steps of uq_t_a, ck_t_a and fk_t_self, and the add_index of ux_t_c
And the classification of the alter_column_type of c is destructive, of the other five safe, and of every step for core.n additive
When write_plan writes that plan, and read_plan reads its plan.json, and then a copy of it whose steps have no key can_be_refused
Then the first gives the same can_be_refused for every step, and the second False for every step
```
