# R-APIC-012

**R-APIC-012** — A field's `accepted_values`, its own or its column's, MUST all be strings when its type is `string` or `char`, whole numbers when it is `smallint`, `integer`, `bigint` or a decimal of scale 0, and booleans when it is `boolean`; a value of another kind MUST be `E404` at the field, naming the field and the value. On any other type a field's own `accepted_values` MUST be `E404`, and those of its column are left out.
