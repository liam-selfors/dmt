# R-PLAN-009

**R-PLAN-009** — `render_sql` MUST return a header comment block (`-- dmt plan for <project> on <target> (<adapter>)` and one `-- <n> additive, <n> safe, <n> destructive` line), then for each step a line `-- [<index>] <classification>: <description>` followed by the SQL and `;`, steps separated by one blank line; an empty plan renders the header and `-- no changes`.
