# R-TYPE-007

**R-TYPE-007** — `LogicalType` values MUST be immutable and hashable,
  and two values produced by parsing texts with the same canonical form
  (e.g. `VARCHAR( 20 )` and `string(20)`) MUST compare equal and hash
  equally, so they can be used as dictionary keys.
