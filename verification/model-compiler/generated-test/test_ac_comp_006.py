# hotdocs-criterion: sha256:9d5645a1285c4e7ec6251f6f165834ad1436aba1979acc0a1cfdd37cad23e547
import importlib.util
import sys
import types as _types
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


def _find_gen():
    try:
        here = Path(model_compiler.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def load_dep(slug):
    gen = _find_gen()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


def _build(module, cls_name, **kwargs):
    cls = getattr(module, cls_name, None) if module is not None else None
    if cls is not None:
        try:
            return cls(**kwargs)
        except Exception:
            pass
    return _types.SimpleNamespace(**kwargs)


def make_project(project_config, project_dir):
    return _build(
        project_config,
        "ProjectConfig",
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def make_target(project_config):
    return _build(
        project_config,
        "TargetConfig",
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def make_doc(loader, project_dir, column_types):
    # Lines:
    # 1 version: 1
    # 2 entities:
    # 3   - name: orders
    # 4     columns:
    # 5       - name: c0
    # 6         type: ...
    ref = _build(
        loader,
        "ModelFileRef",
        package="shop",
        path=str(Path(project_dir) / "models" / "orders.yml"),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    columns = []
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    type_lines = []
    for i, t in enumerate(column_types):
        name_line = 5 + 2 * i
        type_line = name_line + 1
        columns.append({"name": "c" + str(i), "type": t})
        positions["/entities/0/columns/" + str(i)] = name_line
        positions["/entities/0/columns/" + str(i) + "/name"] = name_line
        positions["/entities/0/columns/" + str(i) + "/type"] = type_line
        type_lines.append(type_line)
    data = {"version": 1, "entities": [{"name": "orders", "columns": columns}]}
    doc = _build(loader, "RawDocument", ref=ref, data=data, positions=positions)
    return doc, type_lines


def _setup(tmp_path, column_types):
    project_config = load_dep("project-config")
    loader = load_dep("model-file-loader")
    project_dir = str(tmp_path)
    (tmp_path / "models").mkdir(exist_ok=True)
    project = make_project(project_config, project_dir)
    target = make_target(project_config)
    doc, type_lines = make_doc(loader, project_dir, column_types)
    return project, target, doc, type_lines


def test_valid_types_are_canonicalized(tmp_path):
    project, target, doc, _ = _setup(tmp_path, ["VARCHAR(20)", "number(10,2)"])

    result = model_compiler.compile_documents([doc], project, target)

    diags = list(field(result, "diagnostics"))
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert result.ok is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    cols = field(node, "columns")
    col_types = [field(c, "type") for c in cols]
    assert col_types == ["string(20)", "decimal(10,2)"]


def test_unparseable_type_gives_e205_at_type_line(tmp_path):
    project, target, doc, type_lines = _setup(
        tmp_path, ["VARCHAR(20)", "number(10,2)", "integr"]
    )

    result = model_compiler.compile_documents([doc], project, target)

    diags = list(field(result, "diagnostics"))
    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == type_lines[2]
    assert field(d, "path") == "models/orders.yml"
    assert "integr" in field(d, "message")
    assert result.ok is False
    assert field(result, "manifest") is None