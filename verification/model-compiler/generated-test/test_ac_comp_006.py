# hotdocs-criterion: sha256:bef66426afaee045080f3d1a7bd7a0c834d077558e886b719a2fc9e2dcb99e77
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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


def _doc(loader, project_dir, columns):
    # Layout of the (virtual) YAML file:
    # 1 version: 1
    # 2 entities:
    # 3   - name: things
    # 4     columns:
    # 5       - name: <col0>
    # 6         type: <type0>
    # 7       - name: <col1>
    # 8         type: <type1>
    # ...
    ref = loader.ModelFileRef(
        package="shop",
        path=str(Path(project_dir) / "models" / "things.yml"),
        rel_path="models/things.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "things",
                "columns": [{"name": n, "type": t} for n, t in columns],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    line = 5
    for i, _ in enumerate(columns):
        positions["/entities/0/columns/" + str(i)] = line
        positions["/entities/0/columns/" + str(i) + "/name"] = line
        positions["/entities/0/columns/" + str(i) + "/type"] = line + 1
        line += 2
    return loader.RawDocument(ref=ref, data=data, positions=positions)


def test_ac_comp_006_column_types_parsed_and_bad_type_is_e205(tmp_path):
    loader = _load_dep("model-file-loader")
    project_config = _load_dep("project-config")
    (tmp_path / "models").mkdir()
    project = _project(project_config, tmp_path)
    target = _target(project_config)

    # The two valid types are stored in canonical form.
    good_doc = _doc(
        loader, tmp_path, [("a", "VARCHAR(20)"), ("b", "number(10,2)")]
    )
    good = model_compiler.compile_documents([good_doc], project, target)
    good_diags = list(field(good, "diagnostics"))
    assert not [d for d in good_diags if field(d, "severity") == "error"], [
        str(d) for d in good_diags
    ]
    manifest = field(good, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.things"]
    cols = {field(c, "name"): field(c, "type") for c in field(node, "columns")}
    assert cols["a"] == "string(20)"
    assert cols["b"] == "decimal(10,2)"

    # With the misspelled third type, E205 is reported at its type line.
    bad_doc = _doc(
        loader,
        tmp_path,
        [("a", "VARCHAR(20)"), ("b", "number(10,2)"), ("c", "integr")],
    )
    bad = model_compiler.compile_documents([bad_doc], project, target)
    diags = list(field(bad, "diagnostics"))
    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == 10
    assert field(d, "path") == "models/things.yml"
    assert "integr" in field(d, "message")
    assert field(bad, "manifest") is None
    assert field(bad, "ok") is False