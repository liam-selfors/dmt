# hotdocs-criterion: sha256:90718eea15438aa9ee5a7dc23008c250875eea4a6233a1b7135ad0567696f6c0
"""AC-COMP-012: foreign key column types must be fk_compatible with the
referenced column types (E210 naming both types), and the check is skipped
when the referenced source table declares no columns."""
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


HEADER = "version: 1\n"

CUSTOMER = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "    primary_key: [id]\n"
)


def _child(name, type_text):
    return (
        "  - name: " + name + "\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: \"" + type_text + "\"\n"
        "    foreign_keys:\n"
        "      - columns: [customer_id]\n"
        "        references: ref('customer')\n"
    )


SRC_CHILD = (
    "  - name: orders_src\n"
    "    columns:\n"
    "      - name: region_id\n"
    "        type: string\n"
    "    foreign_keys:\n"
    "      - columns: [region_id]\n"
    "        references: source('ext', 'region')\n"
    "        referenced_columns: [region_id]\n"
)

SOURCES = (
    "sources:\n"
    "  - name: ext\n"
    "    schema: raw\n"
    "    tables:\n"
    "      - name: region\n"
    "        columns: []\n"
)


def _compile(project_dir, entities_text):
    project_config = _dependency("project-config")
    loader = _dependency("model-file-loader")

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        HEADER + "entities:\n" + entities_text + SOURCES, encoding="utf-8"
    )

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    docs = loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _errors(result):
    return [
        d for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]


def _describe(diags):
    return [
        (field(d, "code"), field(d, "node"), field(d, "message")) for d in diags
    ]


def test_ac_comp_012_mismatched_fk_types_give_e210(tmp_path):
    result = _compile(
        tmp_path / "bad",
        CUSTOMER
        + _child("orders_int", "integer")
        + _child("orders_str", "string")
        + _child("orders_dec", "decimal(10,2)")
        + SRC_CHILD,
    )

    errors = _errors(result)
    e210 = [d for d in errors if field(d, "code") == "E210"]

    # Only the string and decimal foreign keys are rejected.
    assert len(e210) == 2, _describe(field(result, "diagnostics"))
    assert len(errors) == 2, _describe(errors)

    def for_entity(name):
        uid = "entity.shop." + name
        return [
            d
            for d in e210
            if field(d, "node") == uid or name in (field(d, "message") or "")
        ]

    str_diags = for_entity("orders_str")
    dec_diags = for_entity("orders_dec")
    assert len(str_diags) == 1, _describe(e210)
    assert len(dec_diags) == 1, _describe(e210)

    str_msg = field(str_diags[0], "message")
    assert "string" in str_msg
    assert "bigint" in str_msg

    dec_msg = field(dec_diags[0], "message")
    assert "decimal(10,2)" in dec_msg.replace(" ", "")
    assert "bigint" in dec_msg

    # The integer and the source foreign keys are accepted.
    assert for_entity("orders_int") == []
    assert for_entity("orders_src") == []
    for d in errors:
        assert field(d, "node") not in (
            "entity.shop.orders_int",
            "entity.shop.orders_src",
        )

    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_ac_comp_012_integer_and_columnless_source_fk_accepted(tmp_path):
    result = _compile(
        tmp_path / "good",
        CUSTOMER + _child("orders_int", "integer") + SRC_CHILD,
    )

    assert _errors(result) == [], _describe(field(result, "diagnostics"))
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    int_fks = field(nodes["entity.shop.orders_int"], "foreign_keys")
    assert len(int_fks) == 1
    assert field(int_fks[0], "ref_unique_id") == "entity.shop.customer"
    assert list(field(int_fks[0], "columns")) == ["customer_id"]
    assert list(field(int_fks[0], "referenced_columns")) == ["id"]

    src_fks = field(nodes["entity.shop.orders_src"], "foreign_keys")
    assert len(src_fks) == 1
    assert field(src_fks[0], "ref_unique_id") == "source.shop.ext.region"
    assert list(field(src_fks[0], "referenced_columns")) == ["region_id"]