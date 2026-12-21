# R-APIC-009

**R-APIC-009** — A field, returned column, filter or path column of type `binary`, `geography`, `array` or `struct` MUST be `E404` naming it and its type. So MUST a filter or sort column of type `json`, and a path or `key` column whose type is not `string`, `char`, `smallint`, `integer`, `bigint`, `uuid` or `date`. A returned column, or a column of a path, whose name does not match `^[A-Za-z][A-Za-z0-9_]*$` MUST be `E404` too.
