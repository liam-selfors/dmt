# hotdocs-criterion: sha256:1968d94861243fbcf4dcad70026d3d8d7f90d753f45f7aedd19ba80b9e70b07a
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
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


PROJECT_WITH_EXT = (
    "name: shop\n"
    "config-version: 1\n"
    "postgres: {extensions: [pg_trgm]}\n"
)

PROJECT_MINIMAL = (
    "name: shop\n"
    "config-version: 1\n"
)

GOOD_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: candidate\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: label\n"
    "        type: string\n"
    "    indexes:\n"
    "      - {columns: [label], postgres: {method: GIN, opclass: [gin_trgm_ops]}}\n"
    "      - {columns: [id]}\n"
    "      - {columns: [id, label], postgres: {opclass: [null, text_pattern_ops]}}\n"
)

PLAIN_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: candidate\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: label\n"
    "        type: string\n"
    "    indexes:\n"
    "      - {columns: [id]}\n"
)


def _model_with_index(index_text):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: candidate\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: label\n"
        "        type: string\n"
        "    indexes:\n"
        "      - " + index_text + "\n"
    )


def _compile(tmp_path, project_yml, model_yml):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")
    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text(project_yml, encoding="utf-8")
    (proj_dir / "models" / "candidate.yml").write_text(model_yml, encoding="utf-8")
    project = project_config.load_project(str(proj_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database=None,
        threads=4,
        credentials={},
    )
    docs = model_file_loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _candidate(manifest):
    nodes = field(manifest, "nodes")
    return nodes["entity.shop.candidate"]


def test_index_postgres_and_platform(tmp_path):
    result = _compile(tmp_path, PROJECT_WITH_EXT, GOOD_MODEL)
    diags = list(field(result, "diagnostics"))
    assert diags == [], [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    indexes = list(field(_candidate(manifest), "indexes"))
    assert len(indexes) == 3
    by_name = {field(ix, "name"): ix for ix in indexes}
    assert field(by_name["ix_candidate_label"], "postgres") == {
        "method": "gin",
        "opclass": ["gin_trgm_ops"],
    }
    assert field(by_name["ix_candidate_id"], "postgres") is None
    assert field(by_name["ix_candidate_id_label"], "postgres") == {
        "method": "btree",
        "opclass": [None, "text_pattern_ops"],
    }
    assert field(manifest, "platform") == {
        "postgres": {"extensions": [{"name": "pg_trgm", "schema": None}]}
    }


def test_unique_non_btree_gives_e220(tmp_path):
    result = _compile(
        tmp_path,
        PROJECT_WITH_EXT,
        _model_with_index("{columns: [label], unique: true, postgres: {method: gin}}"),
    )
    codes = [field(d, "code") for d in field(result, "diagnostics")]
    assert "E220" in codes, codes
    assert field(result, "manifest") is None


def test_opclass_length_mismatch_gives_e221(tmp_path):
    result = _compile(
        tmp_path,
        PROJECT_WITH_EXT,
        _model_with_index("{columns: [label], postgres: {opclass: [a, b]}}"),
    )
    diags = [d for d in field(result, "diagnostics") if field(d, "code") == "E221"]
    assert diags, [str(d) for d in field(result, "diagnostics")]
    assert any(
        "2 operator class(es) for 1 column(s)" in field(d, "message") for d in diags
    ), [field(d, "message") for d in diags]
    assert field(result, "manifest") is None


def test_project_without_extensions_has_platform_none(tmp_path):
    result = _compile(tmp_path, PROJECT_MINIMAL, PLAIN_MODEL)
    errors = [
        d for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    assert field(manifest, "platform") is None