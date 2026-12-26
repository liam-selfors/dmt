# hotdocs-criterion: sha256:63c54077180c473c5f857af5d3e9f922499601415dd64b8ffa278f4d82be61a9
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


def _write_project(root, name, postgres_block, entity_yaml):
    root.mkdir(parents=True, exist_ok=True)
    text = "name: " + name + "\n" + "config-version: 1\n" + postgres_block
    (root / "dmt_project.yml").write_text(text)
    models = root / "models"
    models.mkdir(exist_ok=True)
    (models / "candidate.yml").write_text(entity_yaml)


def _entity_yaml(indexes_yaml):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: candidate\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: label\n"
        "        type: string\n"
        "    indexes:\n" + indexes_yaml
    )


def _compile(root):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")
    project = project_config.load_project(str(root))
    target = project_config.TargetConfig(
        profile_name=field(project, "profile"),
        target_name="dev",
        type="postgres",
        schema="public",
        database="appdb",
        threads=4,
        credentials={"host": "localhost", "port": 5432, "user": "u", "dbname": "appdb"},
    )
    docs = loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


PG_EXT = "postgres:\n  extensions:\n    - pg_trgm\n"

GOOD_INDEXES = (
    "      - columns: [label]\n"
    "        postgres:\n"
    "          method: GIN\n"
    "          opclass: [gin_trgm_ops]\n"
    "      - columns: [id]\n"
    "      - columns: [id, label]\n"
    "        postgres:\n"
    "          opclass: [null, text_pattern_ops]\n"
)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_index_postgres_options_and_platform(tmp_path):
    root = tmp_path / "shop"
    _write_project(root, "shop", PG_EXT, _entity_yaml(GOOD_INDEXES))
    result = _compile(root)
    diags = field(result, "diagnostics")
    assert list(diags) == [], [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.candidate"]
    indexes = field(node, "indexes")
    assert len(indexes) == 3
    assert field(indexes[0], "postgres") == {"method": "gin", "opclass": ["gin_trgm_ops"]}
    assert field(indexes[1], "postgres") is None
    assert field(indexes[2], "postgres") == {
        "method": "btree",
        "opclass": [None, "text_pattern_ops"],
    }
    assert field(manifest, "platform") == {
        "postgres": {"extensions": [{"name": "pg_trgm", "schema": None}]}
    }


def test_unique_non_btree_index_gives_e220(tmp_path):
    root = tmp_path / "shop"
    indexes = (
        "      - columns: [label]\n"
        "        unique: true\n"
        "        postgres:\n"
        "          method: gin\n"
    )
    _write_project(root, "shop", PG_EXT, _entity_yaml(indexes))
    result = _compile(root)
    assert "E220" in _codes(result), [str(d) for d in field(result, "diagnostics")]
    assert field(result, "manifest") is None


def test_opclass_length_mismatch_gives_e221(tmp_path):
    root = tmp_path / "shop"
    indexes = (
        "      - columns: [label]\n"
        "        postgres:\n"
        "          opclass: [a, b]\n"
    )
    _write_project(root, "shop", PG_EXT, _entity_yaml(indexes))
    result = _compile(root)
    e221 = [d for d in field(result, "diagnostics") if field(d, "code") == "E221"]
    assert e221, [str(d) for d in field(result, "diagnostics")]
    assert any(
        "2 operator class(es) for 1 column(s)" in field(d, "message") for d in e221
    )
    assert field(result, "manifest") is None


def test_project_without_extensions_has_platform_none(tmp_path):
    root = tmp_path / "shop"
    indexes = "      - columns: [id]\n"
    _write_project(root, "shop", "", _entity_yaml(indexes))
    result = _compile(root)
    diags = field(result, "diagnostics")
    assert list(diags) == [], [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "platform") is None