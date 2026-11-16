---
id: P-ERD-EXPLORATION
title: The Model Can Be Explored as an Interactive ERD
status: draft
owners: [dmt-core]
---

# The Model Can Be Explored as an Interactive ERD

## Purpose

Anyone can open a browsable documentation site of the model, centred on
an interactive entity-relationship diagram that scales to hundreds of
entities through search, focus, filtering and subject-area grouping, and
that can overlay a pending plan's changes; the diagram also exports to
common diagram formats.

## Scope

In scope: ERD graph, layout, the static docs site and its viewer, the
local server, diagram exports. Out of scope: editing the model from the
UI.

## Capability scenarios

### CS-ERD-001
Covers: P-ERD-EXPLORATION
Kind: generated-test

```gherkin
Given a compiled project with three entities and two foreign keys
When "dmt docs generate" runs
Then target/docs/index.html exists, and the graph data it embeds has 3
  nodes, 2 edges, and a position for every node
```

### CS-ERD-002
Covers: P-ERD-EXPLORATION
Kind: generated-test

```gherkin
Given the same project
When "dmt erd export --format mermaid" runs
Then the output is an erDiagram with one block per entity and one
  relationship line per foreign key
```
