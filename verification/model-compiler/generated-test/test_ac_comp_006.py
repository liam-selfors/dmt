# hotdocs-criterion: sha256:6434a5be3c0253eae9015c4afe17ccc5185a8accfaef3e86b313bf3d2d9f6e66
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _project(project_config, project_dir):
    return project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
        postgres={"extensions": []},
    )


def _target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _document(loader, project_dir, types):
    # Layout of the (virtual) model file:
    # 1 version: 1
    # 2 entities:
    # 3   - name: things
    # 4     columns:
    # 5       - name: c0
    # 6         type: <types[0]>
    # 7       - name: c1
    # 8         type: <types[1]>
    # ...
    rel_path = "models/things.yml"
    ref = loader.ModelFileRef(
        package="shop",
        path=str(Path(project_dir) / rel_path),
        rel_path=rel_path,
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
    line = 5
    for i, t in enumerate(types):
        columns.append({"name": "c" + str(i), "type": t})
        positions["/entities/0/columns/" + str(i)] = line
        positions["/entities/0/columns/" + str(i) + "/name"] = line
        positions["/entities/0/columns/" + str(i) + "/type"] = line + 1
        line += 2
    data = {"version": 1, "entities": [{"name": "things", "columns": columns}]}
    return loader.RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})


def _find_node(manifest, name):
    nodes = field(manifest, "nodes")
    for uid, node in nodes.items():
        if field(node, "name") == name:
            return node
    raise AssertionError("no node named " + repr(name) + " in " + repr(list(nodes)))


def test_ac_comp_006_column_types_parsed_and_bad_type_gives_e205(tmp_path):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    project = _project(project_config, project_dir)
    target = _target(project_config)

    # The two valid types are stored in canonical form.
    doc_ok = _document(loader, project_dir, ["VARCHAR(20)", "number(10,2)"])
    result_ok = model_compiler.compile_documents([doc_ok], project, target)
    diags_ok = field(result_ok, "diagnostics")
    assert field(result_ok, "ok") is True, [str(d) for d in diags_ok]
    manifest = field(result_ok, "manifest")
    assert manifest is not None
    node = _find_node(manifest, "things")
    cols = field(node, "columns")
    by_name = {field(c, "name"): field(c, "type") for c in cols}
    assert by_name["c0"] == "string(20)"
    assert by_name["c1"] == "decimal(10,2)"

    # With the misspelled third type, E205 is reported at its type line.
    doc_bad = _document(loader, project_dir, ["VARCHAR(20)", "number(10,2)", "integr"])
    result_bad = model_compiler.compile_documents([doc_bad], project, target)
    diags = field(result_bad, "diagnostics")
    assert field(result_bad, "ok") is False
    assert field(result_bad, "manifest") is None

    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == 10
    assert field(d, "path") == "models/things.yml"
    assert "integr" in field(d, "message")

    # The first two types gave no E205.
    assert not any(field(x, "line") in (6, 8) for x in e205)