# AC-TSQL-002

Covers: R-TSQL-002
Kind: generated-test

```gherkin
Given the three variants
When render_type is called on string, string(5000), timestamp_tz, boolean, uuid, json for each
Then sqlserver gives NVARCHAR(MAX), NVARCHAR(MAX), DATETIMEOFFSET, BIT, UNIQUEIDENTIFIER, NVARCHAR(MAX); synapse gives NVARCHAR(4000), UnsupportedOperation, DATETIMEOFFSET, BIT, UNIQUEIDENTIFIER, NVARCHAR(4000); fabric gives VARCHAR(8000), VARCHAR(5000), UnsupportedOperation, BIT, UNIQUEIDENTIFIER, VARCHAR(8000);
  and logical_type("NVARCHAR(20)") is string(20), logical_type("DATETIME2(7)") is timestamp
```
