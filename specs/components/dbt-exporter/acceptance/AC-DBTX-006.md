# AC-DBTX-006

Covers: R-DBTX-005
Kind: generated-test

```gherkin
Given a manifest with entity core.customer (id bigint primary key described "{{ 7 * 7 }} {% raw %}", description "Total {# n #}") and check ck_customer_id "id <> 7 OR '{{' = '{{'", exported with contracts
When export is called
Then sources/core.yml contains the table description "Total {{ '{#' }} n #}" and the column description "{{ '{{' }} 7 * 7 }} {{ '{%' }} raw %}", and models/core/_contracts.yml contains the check expression "id <> 7 OR '{{ '{{' }}' = '{{ '{{' }}'"
And rendering each YAML file with jinja2.sandbox.ImmutableSandboxedEnvironment and parsing it with yaml.safe_load gives back "Total {# n #}", "{{ 7 * 7 }} {% raw %}" and "id <> 7 OR '{{' = '{{'"
And a manifest whose texts hold no "{{", "{%" or "{#" exports the same files as before this change
```
