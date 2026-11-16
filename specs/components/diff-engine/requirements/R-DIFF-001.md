# R-DIFF-001

**R-DIFF-001** — Each entity MUST be matched to the catalog node with the same `relation_key`. When none exists and the entity has `renamed_from`, the catalog node whose relation key is the entity's with the name replaced by `renamed_from` MUST be matched instead, producing a `rename_table` change, and the rest of the comparison uses that node. An entity with no match MUST produce one `create_table` change and nothing else.
