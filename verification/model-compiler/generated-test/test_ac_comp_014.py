# hotdocs-criterion: sha256:77758ccff4b20533d7d68a0e59ddc801d40ef414d4421964429220b32416d52f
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
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project_and_target(tmp_path):
    pc = _dep("project-config")
    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={"host": "localhost", "dbname": "shop", "user": "u"},
    )
    return project, target


def _doc(tmp_path, entity):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(models / "customer.yml"),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": [entity]}
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _entity(with_index):
    entity = {
        "name": "customer",
        "columns": [
            {"name": "Id", "type": "bigint"},
            {"name": "name", "type": "string"},
        ],
        "primary_key": ["id"],
        "unique_keys": [{"columns": ["NAME"]}],
    }
    if with_index:
        entity["indexes"] = [{"columns": ["nme"]}]
    return entity


def test_ac_comp_014_keys_store_declared_spelling(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_index=False))
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert field(result, "ok"), [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]
    uks = field(node, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]
    assert not any(field(d, "code") == "E211" for d in diags)


def test_ac_comp_014_index_unknown_column_gives_e211(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _doc(tmp_path, _entity(with_index=True))
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert not field(result, "ok")
    assert field(result, "manifest") is None
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert len(e211) == 1, [str(d) for d in diags]
    d = e211[0]
    assert field(d, "severity") == "error"
    assert "nme" in field(d, "message")