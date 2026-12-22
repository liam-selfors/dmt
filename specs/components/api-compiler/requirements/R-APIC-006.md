# R-APIC-006

**R-APIC-006** — `user` MUST be the entity of `current_user` and its primary key column; an entity whose primary key is not exactly one column is `E406` at `current_user`'s `entity`. Without `current_user`, `user` is `None`, and every endpoint whose `access` is `signed_in` MUST be `E406` naming the endpoint, at the operation or the route. A `guard` that applies to an endpoint whose `access` is `public` MUST be `E406` naming the endpoint, at the guard.
