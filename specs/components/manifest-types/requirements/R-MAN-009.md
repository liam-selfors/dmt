# R-MAN-009

**R-MAN-009** — `Column` MUST have the field `default_sql: bool = False`, after `renamed_from`. `manifest_to_dict` MUST write the key `default_sql` with value `true` only for a column where it is true, and leave it out otherwise, so the dict and `node_checksum` of every node without a raw default are unchanged; `manifest_from_dict` MUST read it as `false` when absent (a manifest from an older dmt_audit row) (D16).
