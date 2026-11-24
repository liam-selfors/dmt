# hotdocs-criterion: sha256:795b37b7f30f332bf79b6be50bed2af9d1a6ebcd68fdbdf7c5a9aaed69f8e603
import re

import ddl_importer


TEXT = "CREATE VIEW v AS SELECT 1; THIS IS NOT SQL; CREATE TABLE a (x INT);"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mentions_number(text, n):
    return re.search(r"(?<![0-9])" + str(n) + r"(?![0-9])", text) is not None


def _run():
    return ddl_importer.import_ddl(TEXT, "duckdb")


def test_table_a_is_imported():
    result = _run()
    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert "table.public.a" in nodes
    node = nodes["table.public.a"]
    assert field(node, "name") == "a"
    assert field(node, "schema") == "public"
    column_names = [field(c, "name") for c in field(node, "columns")]
    assert column_names == ["x"]


def test_view_and_garbage_are_not_catalogued():
    result = _run()
    nodes = field(field(result, "catalog"), "nodes")
    assert list(nodes.keys()) == ["table.public.a"]


def test_warning_names_statement_1_create_view():
    result = _run()
    warnings = list(field(result, "warnings"))
    matching = [
        w for w in warnings
        if _mentions_number(str(w), 1)
        and ("create" in str(w).lower() or "view" in str(w).lower())
    ]
    assert matching, warnings
    # statement 1 is a recognised statement kind, not unparsable
    assert not any("unparsable" in str(w).lower() for w in matching
                   if not _mentions_number(str(w), 2)), warnings


def test_warning_names_statement_2_unparsable():
    result = _run()
    warnings = list(field(result, "warnings"))
    matching = [
        w for w in warnings
        if _mentions_number(str(w), 2) and "unparsable" in str(w).lower()
    ]
    assert matching, warnings


def test_exactly_two_warnings_and_none_for_statement_3():
    result = _run()
    warnings = list(field(result, "warnings"))
    assert len(warnings) == 2, warnings
    assert not any(_mentions_number(str(w), 3) for w in warnings), warnings