# hotdocs-criterion: sha256:02d794653fbf945c9f2bf713c13f1a3c64ba85f040e1dcfb6086105c7f9d14cc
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


MODEL_WITH_BAD_INDEX = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: Id\n"
    "        type: integer\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [NAME]\n"
    "    indexes:\n"
    "      - columns: [nme]\n"
)

MODEL_WITHOUT_BAD_INDEX = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: Id\n"
    "        type: integer\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [NAME]\n"
)


def _setup(tmp_path, model_text):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models" / "customer.yml").write_text(model_text)

    project = project_config.load_project(str(proj))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="db",
        threads=4,
        credentials={"host": "localhost", "user": "u", "dbname": "db"},
    )
    docs = model_file_loader.load_all(project, target=target)
    return docs, project, target


def test_ac_comp_014_index_on_missing_column_gives_e211(tmp_path):
    docs, project, target = _setup(tmp_path, MODEL_WITH_BAD_INDEX)
    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    e211 = [d for d in diagnostics if field(d, "code") == "E211"]
    assert e211, "expected an E211 diagnostic, got: " + repr([str(d) for d in diagnostics])
    assert any("nme" in field(d, "message") for d in e211), repr([str(d) for d in e211])
    assert all(field(d, "severity") == "error" for d in e211)
    # The case-insensitive matches (id, NAME) must not produce E211.
    for d in e211:
        assert "nme" in field(d, "message"), "unexpected E211: " + str(d)

    assert result.ok is False
    assert field(result, "manifest") is None


def test_ac_comp_014_keys_store_declared_column_spelling(tmp_path):
    docs, project, target = _setup(tmp_path, MODEL_WITHOUT_BAD_INDEX)
    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    assert result.ok is True, repr([str(d) for d in diagnostics])
    assert not [d for d in diagnostics if field(d, "code") == "E211"]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]

    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]

    uks = list(field(node, "unique_keys"))
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]