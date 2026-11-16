# R-TYPE-006

**R-TYPE-006** — `fk_compatible(child, parent)` MUST return `True`
  exactly when: the two are equal; or both are in the integer family;
  or both are in the string family (`string`, `char`, any length); or
  both are `decimal` with equal scale; or both are `binary`. Every other
  pair, including `uuid` with `string`, returns `False`.
