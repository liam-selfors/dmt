# R-COMP-008

**R-COMP-008** — Column `unique: true` MUST add a unique key `uq_<entity>_<column>` after the declared `unique_keys`, and every unique key without a name MUST get `uq_<entity>_<col1>_..._<colN>`, each `<col>` in the column's declared spelling (R-COMP-014), here and in index names. Indexes without names MUST get `ix_<entity>_<col1>_..._<colN>`; checks without names `ck_<entity>_<n>` numbered from 1 among unnamed checks in order.
