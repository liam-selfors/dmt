# R-ITASK-010

**R-ITASK-010** — `dmt import warehouse` MUST print each line of `reverse-engineer` `skipped_objects(catalog, adapter_type=<the target's type>)` as `warning: <line>` on standard error, after the lines of R-ITASK-008 and before it writes any file, and still exit 0 when it wrote the files. `<line>` is printed as given: `warning: skipped index ux_orders_note on shop.orders: an expression or partial index can't be modelled yet` (D21, liam-selfors/dmt#80).
