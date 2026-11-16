# R-MAN-002

**R-MAN-002** — `manifest_from_dict` MUST raise `ManifestFormatError` when `metadata.dmt_schema_version` is missing or is not `1`, naming the version found, and when any node lacks `unique_id`, `resource_type`, `name` or `columns`. Unknown keys inside a node MUST be ignored so newer minor additions stay readable.
