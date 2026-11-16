# AC-TYPE-008

Covers: R-TYPE-005
Kind: generated-test

```gherkin
Given the pairs (array<smallint>, array<integer>), (struct<a:integer>, struct<a:bigint,b:string>), (struct<a:integer,b:string>, struct<a:integer>), (struct<a:integer>, struct<A:string>), (binary(8), binary)
When classify_change is called on each pair
Then the results are widening, widening, narrowing, narrowing, widening
```
