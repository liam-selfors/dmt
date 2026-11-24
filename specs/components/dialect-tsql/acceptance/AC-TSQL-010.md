# AC-TSQL-010

Covers: R-TSQL-002
Kind: generated-test

```gherkin
Given dialect("sqlserver"), dialect("synapse") and dialect("fabric")
When render_type is called on char(3), binary, binary(16), geography, string and json for each
Then sqlserver gives NCHAR(3), VARBINARY(MAX), VARBINARY(16), GEOGRAPHY, NVARCHAR(MAX), NVARCHAR(MAX)
And synapse gives NCHAR(3), VARBINARY(8000), VARBINARY(16), UnsupportedOperation for geography, NVARCHAR(4000), NVARCHAR(4000)
And fabric gives CHAR(3), VARBINARY(8000), VARBINARY(16), UnsupportedOperation for geography, VARCHAR(8000), VARCHAR(8000)
```
