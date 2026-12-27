# hotdocs-criterion: sha256:8682afbcda4879a45756b1e14d57a1b19cf3d78c3d36eb79e3f17a0188d8129b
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


def _project_config():
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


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


def _compile(project_dir):
    pc = _project_config()
    project = pc.load_project(str(project_dir))
    target = pc.load_target(project, profiles_dir=str(project_dir), target="dev")
    return model_compiler.compile_project(project, target)


def _entity_ids(manifest):
    nodes = field(manifest, "nodes")
    return {
        uid for uid, node in nodes.items()
        if field(node, "resource_type") == "entity"
    }


def test_null_folder_config_counts_as_not_given(tmp_path):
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
    _write(proj / "profiles.yml", PROFILES)
    _write(proj / "models" / "t.yml", _entity_file("t"))

    result = _compile(proj)
    diags = [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok"), diags
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.t" in nodes, list(nodes)
    node = nodes["entity.shop.t"]
    assert field(node, "schema") == "main"
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "enforcement") == "auto"


def test_folder_enabled_zero_disables_entities(tmp_path):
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
    _write(proj / "profiles.yml", PROFILES)
    _write(proj / "models" / "legacy" / "old_thing.yml", _entity_file("old_thing"))
    _write(proj / "models" / "keep.yml", _entity_file("keep"))

    result = _compile(proj)
    diags = [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok"), diags
    manifest = field(result, "manifest")
    assert manifest is not None
    assert _entity_ids(manifest) == {"entity.shop.keep"}