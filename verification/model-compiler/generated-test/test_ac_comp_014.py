# hotdocs-criterion: sha256:911dc37b2a50b47f664378651549f9a36540a95a189f0ea527b4636e03a752a4
import importlib.util
import os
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


ENTITY_HEAD = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: Id\n"
    "        type: bigint\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [NAME]\n"
)

BAD_INDEX = (
    "    indexes:\n"
    "      - columns: [nme]\n"
)


def _compile(project_dir, model_text):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(model_text)

    project = project_config.load_project(str(project_dir))
    defaults = dict(field(project, "defaults"))
    defaults["schema"] = "main"
    defaults["audit_schema"] = "main"
    project.defaults = defaults

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    return nodes[uid]


def test_ac_comp_014_key_columns_stored_with_declared_spelling(tmp_path):
    result = _compile(tmp_path / "good", ENTITY_HEAD)
    diags = list(field(result, "diagnostics"))
    assert not [d for d in diags if field(d, "severity") == "error"], [str(d) for d in diags]
    assert result.ok is True
    manifest = field(result, "manifest")
    assert manifest is not None

    node = _node(manifest, "entity.shop.customer")
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]

    uks = list(field(node, "unique_keys"))
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]


def test_ac_comp_014_index_on_unknown_column_gives_e211(tmp_path):
    result = _compile(tmp_path / "bad", ENTITY_HEAD + BAD_INDEX)
    assert result.ok is False
    assert field(result, "manifest") is None

    diags = list(field(result, "diagnostics"))
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert e211, [str(d) for d in diags]
    assert any(field(d, "severity") == "error" for d in e211)
    assert any("nme" in field(d, "message") for d in e211), [str(d) for d in e211]
    # The correctly-matched keys must not raise E211 for Id/name.
    for d in e211:
        msg = field(d, "message")
        assert "NAME" not in msg.replace("nme", "")