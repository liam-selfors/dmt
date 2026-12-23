# R-APIC-005

**R-APIC-005** — `E408` MUST be reported, naming the column, for: a column in `filters` or `sort`, as written, that is not one of the resource's returned columns; a column of a resource's `key` that is classified `pii`, `restricted` or `confidential` and is not one of its returned columns; and a path's column that is so classified and is returned by no resource of its entity in the section. It is not reported for columns this component adds itself: the default sort and the primary key at its end. A resource without `list` and `get` is not checked.
