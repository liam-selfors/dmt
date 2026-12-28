# hotdocs-criterion: sha256:1000aa99f588fc70a9303362297c9c264aa5bc484103b8c82ceef81e4d5f3165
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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _entity_p():
    return (
        "  - name: p\n"
        "    schema: shop\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
    )


def _entity_head(name):
    return (
        "  - name: " + name + "\n"
        "    schema: shop\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: n\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
    )


def _compile(tmp_path, sub, entities_yaml, adapter_type):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")
    project_dir = tmp_path / sub
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "shop.yml").write_text(
        "version: 1\nentities:\n" + entities_yaml
    )
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter_type,
        schema="shop",
        database=None,
        threads=4,
        credentials={},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "shop"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "shop"
    docs = loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _e217(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E217"]


def _scenario1_yaml():
    out = _entity_p()
    for name in ("a", "b"):
        out += _entity_head(name)
        out += (
            "    checks:\n"
            "      - name: positive\n"
            "        expression: " + repr("n > 0") + "\n"
            "    foreign_keys:\n"
            "      - name: fk_parent\n"
            "        columns: [n]\n"
            "        references: \"ref('p')\"\n"
        )
    return out


def test_check_and_fk_names_per_table_on_postgres(tmp_path):
    result = _compile(tmp_path, "s1pg", _scenario1_yaml(), "postgres")
    diags = list(field(result, "diagnostics"))
    assert diags == [], [str(d) for d in diags]


def test_check_and_fk_names_schema_wide_on_snowflake(tmp_path):
    result = _compile(tmp_path, "s1sf", _scenario1_yaml(), "snowflake")
    e217 = _e217(result)
    assert len(e217) == 2, [str(d) for d in field(result, "diagnostics")]
    msgs = [field(d, "message").lower() for d in e217]
    positive = [m for m in msgs if "positive" in m]
    fk = [m for m in msgs if "fk_parent" in m]
    assert len(positive) == 1, msgs
    assert len(fk) == 1, msgs
    assert positive[0] != fk[0]


def test_index_and_unique_key_share_schema_namespace_on_postgres(tmp_path):
    entities = (
        _entity_p()
        + _entity_head("a")
        + "    indexes:\n"
        "      - name: ix_n\n"
        "        columns: [n]\n"
        + _entity_head("b")
        + "    unique_keys:\n"
        "      - name: IX_N\n"
        "        columns: [n]\n"
    )
    result = _compile(tmp_path, "s2", entities, "postgres")
    e217 = _e217(result)
    assert len(e217) == 1, [str(d) for d in field(result, "diagnostics")]


def test_check_and_unique_key_same_entity_on_postgres(tmp_path):
    entities = (
        _entity_p()
        + _entity_head("a")
        + "    checks:\n"
        "      - name: positive\n"
        "        expression: " + repr("n > 0") + "\n"
        "    unique_keys:\n"
        "      - name: positive\n"
        "        columns: [n]\n"
        + _entity_head("b")
    )
    result = _compile(tmp_path, "s3", entities, "postgres")
    e217 = _e217(result)
    assert len(e217) == 1, [str(d) for d in field(result, "diagnostics")]