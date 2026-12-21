# hotdocs-criterion: sha256:3d27d0c186b267598c54b54ec0c3dc1b3aed42d2d0488f95ec9ea019dd771ff4
import re

import ddl_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mentions_number(text, n):
    return re.search(r"(?<!\d)" + str(n) + r"(?!\d)", text) is not None


def test_ac_ddl_004_unsupported_and_unparsable_statements_warn_and_are_skipped():
    text = "CREATE VIEW v AS SELECT 1; THIS IS NOT SQL; CREATE TABLE a (x INT);"

    result = ddl_importer.import_ddl(text, "duckdb")

    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert "table.public.a" in nodes, "expected table.public.a in catalog nodes, got " + repr(list(nodes))

    node = nodes["table.public.a"]
    assert field(node, "name") == "a"
    assert field(node, "schema") == "public"

    # The view was skipped, not imported as a table.
    assert not any(
        str(uid).endswith(".v") for uid in nodes
    ), "view v must be skipped, got " + repr(list(nodes))

    warnings = [str(w) for w in field(result, "warnings")]
    assert warnings, "expected warnings"

    # Statement 2 is unparsable.
    unparsable = [w for w in warnings if "unparsable" in w.lower() and _mentions_number(w, 2)]
    assert unparsable, "expected a warning naming statement 2 as unparsable, got " + repr(warnings)

    # Statement 1 is a create view: unsupported, but not unparsable.
    view_warnings = [
        w
        for w in warnings
        if _mentions_number(w, 1)
        and "unparsable" not in w.lower()
        and ("create" in w.lower() or "view" in w.lower())
    ]
    assert view_warnings, "expected a warning naming statement 1 (create view), got " + repr(warnings)