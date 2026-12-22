# AC-REV-009

Covers: R-REV-008
Kind: generated-test

```gherkin
Given a catalog table main.t described "Total {{ 7 * 7 }}", with column id bigint (primary key, described "a {% b %} c {# d #}"), column note string with default "'{{x}}'", and the check ck_note "note <> '{%'"
When model files are produced with keep_constraint_names true
Then the file's text contains "Total {{ '{{' }} 7 * 7 }}", "a {{ '{%' }} b %} c {{ '{#' }} d #}", "'{{ '{{' }}x}}'" and "note <> '{{ '{%' }}'", and does not contain "{{ 7"
And rendering that text with jinja2.sandbox.ImmutableSandboxedEnvironment and parsing it with yaml.safe_load gives the description "Total {{ 7 * 7 }}", the column description "a {% b %} c {# d #}", the default "'{{x}}'" and the expression "note <> '{%'"
And a catalog whose texts hold no "{{", "{%" or "{#" gives the same file text as before this change
```
