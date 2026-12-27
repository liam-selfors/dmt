# hotdocs-criterion: sha256:5b4a0a84299425f4436c1c5f097971ede7d5c372f7f47a2ac6f736d877c30a06
import importlib.util
import os
import re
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


def _candidate_roots():
    roots = []
    mc_file = getattr(model_compiler, "__file__", None)
    if mc_file:
        for p in Path(mc_file).resolve().parents:
            roots.append(p)
    for p in [Path(os.getcwd()).resolve()] + list(Path(os.getcwd()).resolve().parents):
        roots.append(p)
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        for base in bases:
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _project_config():
    existing = sys.modules.get("project_config")
    if existing is not None and hasattr(existing, "load_project") and hasattr(existing, "TargetConfig"):
        return existing
    path = _dep_path("project-config")
    assert path is not None, "project-config module not found"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _make_project(tmp_path, model_text):
    project_config = _project_config()
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "sources.yml").write_text(model_text)
    project = project_config.load_project(str(project_dir))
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


def _names(message, word):
    return re.search(r"(?<![A-Za-z0-9_$])" + re.escape(word) + r"(?![A-Za-z0-9_$])", message) is not None


def test_undeclared_source_key_columns_are_e211(tmp_path):
    model_text = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t_pk\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        primary_key: [zz]\n"
        "      - name: t_uq\n"
        "        columns:\n"
        "          - name: a\n"
        "            type: integer\n"
        "        unique_keys:\n"
        "          - columns: [yy]\n"
    )
    project, target = _make_project(tmp_path, model_text)
    result = model_compiler.compile_project(project, target)

    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    rendered = [str(d) for d in errors]

    assert len(errors) == 2, rendered
    assert all(field(d, "code") == "E211" for d in errors), rendered
    zz = [d for d in errors if _names(field(d, "message"), "zz")]
    yy = [d for d in errors if _names(field(d, "message"), "yy")]
    assert len(zz) == 1, rendered
    assert len(yy) == 1, rendered
    assert zz[0] is not yy[0], rendered
    assert result.ok is False
    assert field(result, "manifest") is None


def test_source_without_columns_keeps_keys_as_written(tmp_path):
    model_text = (
        "version: 1\n"
        "sources:\n"
        "  - name: raw\n"
        "    schema: raw\n"
        "    tables:\n"
        "      - name: t_bare\n"
        "        columns: []\n"
        "        primary_key: [zz]\n"
    )
    project, target = _make_project(tmp_path, model_text)
    result = model_compiler.compile_project(project, target)

    diagnostics = list(field(result, "diagnostics"))
    assert result.ok is True, [str(d) for d in diagnostics]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    sources = [
        n for n in nodes.values()
        if field(n, "resource_type") == "source" and field(n, "name") == "t_bare"
    ]
    assert len(sources) == 1, list(nodes.keys())
    node = sources[0]
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["zz"]