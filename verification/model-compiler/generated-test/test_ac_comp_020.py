# hotdocs-criterion: sha256:fde1f958202cd205636ac1a5c0334824e920a379cd092edcde856c89193c6a20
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_project(tmp_path, model_text):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "sources.yml").write_text(model_text)
    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"
    target = project_config.TargetConfig(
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


def test_undeclared_source_key_columns_are_e211(tmp_path):
    model_text = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t1\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        primary_key: [zz]\n"
        "      - name: t2\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        unique_keys:\n"
        "          - columns: [yy]\n"
    )
    project, target = _make_project(tmp_path, model_text)
    result = model_compiler.compile_project(project, target)

    errors = _errors(result)
    codes = [field(d, "code") for d in errors]
    assert len(errors) == 2, [str(d) for d in errors]
    assert codes == ["E211", "E211"] or sorted(codes) == ["E211", "E211"], codes

    zz = [d for d in errors if "zz" in field(d, "message") and "yy" not in field(d, "message")]
    yy = [d for d in errors if "yy" in field(d, "message") and "zz" not in field(d, "message")]
    assert len(zz) == 1, [str(d) for d in errors]
    assert len(yy) == 1, [str(d) for d in errors]

    assert result.ok is False
    assert field(result, "manifest") is None


def test_source_without_columns_keeps_keys_as_written(tmp_path):
    model_text = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t1\n"
        "        columns: []\n"
        "        primary_key: [zz]\n"
    )
    project, target = _make_project(tmp_path, model_text)
    result = model_compiler.compile_project(project, target)

    assert result.ok is True, [str(d) for d in field(result, "diagnostics")]
    assert _errors(result) == []

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    source_nodes = [n for n in nodes.values() if field(n, "resource_type") == "source"]
    assert len(source_nodes) == 1
    node = source_nodes[0]
    assert field(node, "unique_id") == "source.shop.raw.t1"
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["zz"]