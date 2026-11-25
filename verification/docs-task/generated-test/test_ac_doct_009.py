# hotdocs-criterion: sha256:d559a807833a6c39e68c42492e9631f7447309d9143b535a54eea468ad92fe57
import importlib.util
import os
import sys
from pathlib import Path

import docs_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _exporters_path():
    gen = next(p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "erd-exporters"
    flat = base / "erd_exporters.py"
    if flat.is_file():
        return flat.resolve()
    return (base / "erd_exporters" / "__init__.py").resolve()


def _matching_loaded(expected):
    mod = sys.modules.get("erd_exporters")
    if mod is None:
        return None
    f = getattr(mod, "__file__", None)
    if not f:
        return None
    try:
        if Path(f).resolve() == expected:
            return mod
    except Exception:
        return None
    return None


def _write_project(d):
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(d / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (d / "profiles.yml").write_text(profiles)
    models = d / "models"
    models.mkdir()
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: email\n"
        "        type: string\n"
        "    primary_key: [customer_id]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "    primary_key: [order_id]\n"
        "    foreign_keys:\n"
        "      - name: fk_orders_customer\n"
        "        columns: [customer_id]\n"
        "        references: \"ref('customer')\"\n"
    )
    (models / "shop.yml").write_text(model)


def _node_ids(graph):
    return [field(n, "id") for n in field(graph, "nodes")]


def test_ac_doct_009_erd_export_selection(tmp_path, monkeypatch, capsys):
    proj = tmp_path / "shop"
    proj.mkdir()
    _write_project(proj)
    d = str(proj)
    monkeypatch.chdir(str(tmp_path))

    expected = _exporters_path()
    if _matching_loaded(expected) is None:
        load_module(str(expected), "erd_exporters")

    base = ["erd", "export", "--project-dir", d, "--profiles-dir", d, "--format", "dot"]

    rc = docs_task.main(list(base))
    assert rc == 0
    capsys.readouterr()

    exporters = _matching_loaded(expected)
    assert exporters is not None

    recorded = []

    def fake_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        recorded.append(graph)
        return ""

    monkeypatch.setattr(exporters, "export", fake_export)

    rc = docs_task.main(list(base) + ["-s", "orders"])
    assert rc == 0
    rc = docs_task.main(list(base) + ["-s", "+orders"])
    assert rc == 0
    rc = docs_task.main(list(base))
    assert rc == 0
    capsys.readouterr()

    assert len(recorded) == 3

    g1, g2, g3 = recorded

    assert _node_ids(g1) == ["entity.shop.orders"]
    assert list(field(g1, "edges")) == []

    for g in (g2, g3):
        assert sorted(_node_ids(g)) == ["entity.shop.customer", "entity.shop.orders"]
        edges = list(field(g, "edges"))
        assert len(edges) == 1
        e = edges[0]
        assert field(e, "source") == "entity.shop.orders"
        assert field(e, "target") == "entity.shop.customer"
        assert field(e, "name") == "fk_orders_customer"