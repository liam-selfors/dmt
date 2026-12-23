# hotdocs-criterion: sha256:a2a8c26434783792c65c26a81397f74e21a63009d40bb706f31a189c015befce
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config_module():
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _entity_file(name):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
    )


def _target(pc):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _diag_text(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_null_folder_configs_count_as_not_given(tmp_path):
    pc = _project_config_module()
    proj = tmp_path / "proj"
    _write(
        proj / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    \"+enabled\": null\n"
        "    \"+schema\": null\n"
        "    \"+enforcement\": null\n",
    )
    _write(proj / "models" / "t.yml", _entity_file("t"))

    project = pc.load_project(str(proj))
    target = _target(pc)
    result = model_compiler.compile_project(project, target)

    assert field(result, "ok") is True, _diag_text(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.t" in nodes, list(nodes)
    node = nodes["entity.shop.t"]
    assert field(node, "schema") == "main"
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "columns") == ["id"]
    assert field(pk, "enforcement") == "auto"


def test_folder_enabled_zero_disables_entities(tmp_path):
    pc = _project_config_module()
    proj = tmp_path / "proj"
    _write(
        proj / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    legacy:\n"
        "      \"+enabled\": 0\n",
    )
    _write(proj / "models" / "legacy" / "old.yml", _entity_file("old_t"))
    _write(proj / "models" / "keep.yml", _entity_file("keep_t"))

    project = pc.load_project(str(proj))
    target = _target(pc)
    result = model_compiler.compile_project(project, target)

    assert field(result, "ok") is True, _diag_text(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    entity_ids = {
        uid for uid, n in nodes.items() if field(n, "resource_type") == "entity"
    }
    assert entity_ids == {"entity.shop.keep_t"}, sorted(nodes)
    assert "entity.shop.old_t" not in nodes