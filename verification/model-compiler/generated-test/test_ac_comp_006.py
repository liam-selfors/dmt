# hotdocs-criterion: sha256:48c96c404dec3c0746adf785ceb60c5f57171bb947b01201df3dafc1f370464c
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


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


YAML_THREE = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: VARCHAR(20)\n"
    "      - name: amount\n"
    "        type: number(10,2)\n"
    "      - name: qty\n"
    "        type: integr\n"
)

YAML_TWO = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: VARCHAR(20)\n"
    "      - name: amount\n"
    "        type: number(10,2)\n"
)


def _positions(ncols):
    pos = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    for i in range(ncols):
        start = 5 + 2 * i
        pos["/entities/0/columns/" + str(i)] = start
        pos["/entities/0/columns/" + str(i) + "/name"] = start
        pos["/entities/0/columns/" + str(i) + "/type"] = start + 1
    return pos


def _build(tmp_path, columns, yaml_text):
    mfl = _dep("model-file-loader")
    pc = _dep("project-config")

    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_path = proj_dir / "models" / "orders.yml"
    model_path.write_text(yaml_text)

    ref = mfl.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [{"name": "orders", "columns": columns}],
    }
    doc = mfl.RawDocument(ref=ref, data=data, positions=_positions(len(columns)))

    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(proj_dir),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return [doc], project, target


def test_invalid_type_gives_e205_at_type_line(tmp_path):
    columns = [
        {"name": "code", "type": "VARCHAR(20)"},
        {"name": "amount", "type": "number(10,2)"},
        {"name": "qty", "type": "integr"},
    ]
    docs, project, target = _build(tmp_path, columns, YAML_THREE)
    result = model_compiler.compile_documents(docs, project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == 10
    assert field(d, "path") == "models/orders.yml"
    assert "integr" in field(d, "message")
    # Only the third column's type is in error
    assert all(field(x, "line") != 6 and field(x, "line") != 8 for x in e205)


def test_valid_types_stored_canonically(tmp_path):
    columns = [
        {"name": "code", "type": "VARCHAR(20)"},
        {"name": "amount", "type": "number(10,2)"},
    ]
    docs, project, target = _build(tmp_path, columns, YAML_TWO)
    result = model_compiler.compile_documents(docs, project, target)

    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    assert not [d for d in diags if field(d, "code") == "E205"]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    cols = field(node, "columns")
    by_name = {field(c, "name"): field(c, "type") for c in cols}
    assert by_name["code"] == "string(20)"
    assert by_name["amount"] == "decimal(10,2)"