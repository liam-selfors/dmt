# hotdocs-criterion: sha256:ba2635c9e58389391953627f328d2982068ffa6611a4a228c5ab635fdf64c272
import importlib.util
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _project_config_module():
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _make_project(tmp_path, model_yaml):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "sources.yml").write_text(model_yaml)
    pc = _project_config_module()
    project = pc.load_project(str(project_dir))
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def test_undeclared_key_columns_on_source_tables_are_e211(tmp_path):
    model_yaml = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t_pk\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        primary_key:\n"
        "          - zz\n"
        "      - name: t_uq\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        unique_keys:\n"
        "          - columns:\n"
        "              - yy\n"
    )
    project, target = _make_project(tmp_path, model_yaml)
    result = model_compiler.compile_project(project, target)

    errors = _errors(result)
    assert len(errors) == 2, [str(e) for e in errors]
    assert all(field(e, "code") == "E211" for e in errors), [str(e) for e in errors]
    zz = [e for e in errors if "zz" in field(e, "message")]
    yy = [e for e in errors if "yy" in field(e, "message")]
    assert len(zz) == 1, [str(e) for e in errors]
    assert len(yy) == 1, [str(e) for e in errors]
    assert zz[0] is not yy[0]
    assert result.ok is False
    assert field(result, "manifest") is None


def test_source_table_without_columns_keeps_keys_as_written(tmp_path):
    model_yaml = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t_bare\n"
        "        columns: []\n"
        "        primary_key:\n"
        "          - zz\n"
    )
    project, target = _make_project(tmp_path, model_yaml)
    result = model_compiler.compile_project(project, target)

    assert result.ok is True, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    uid = "source.shop.raw.t_bare"
    assert uid in nodes, list(nodes)
    node = nodes[uid]
    assert field(node, "resource_type") == "source"
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["zz"]