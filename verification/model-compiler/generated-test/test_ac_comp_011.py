# hotdocs-criterion: sha256:a411e8fdc9189b440214dab696b2ee322025df96d91032695e739d9aedbaafd8
import importlib.util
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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


CUSTOMER_YAML = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [email]\n"
)


def compile_child(tmp_path, child_yaml):
    project_config = load_dep("project-config")
    loader = load_dep("model-file-loader")

    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj_dir / "models" / "m.yml").write_text(
        "version: 1\nentities:\n" + CUSTOMER_YAML + child_yaml
    )

    project = project_config.load_project(str(proj_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

    docs = loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def child_fk(result):
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    fks = field(node, "foreign_keys")
    assert len(fks) == 1
    return fks[0]


def test_unset_referenced_columns_resolve_to_primary_key(tmp_path):
    child = (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: oid\n"
        "        type: bigint\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "    primary_key: [oid]\n"
        "    foreign_keys:\n"
        "      - columns: [customer_id]\n"
        "        references: ref('customer')\n"
    )
    result = compile_child(tmp_path, child)
    assert field(result, "ok") is True, codes(result)
    fk = child_fk(result)
    assert [c.lower() for c in field(fk, "referenced_columns")] == ["id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"


def test_referenced_columns_matching_unique_key_accepted(tmp_path):
    child = (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: oid\n"
        "        type: bigint\n"
        "      - name: customer_email\n"
        "        type: string\n"
        "    primary_key: [oid]\n"
        "    foreign_keys:\n"
        "      - columns: [customer_email]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [email]\n"
    )
    result = compile_child(tmp_path, child)
    assert "E208" not in codes(result)
    assert "E209" not in codes(result)
    assert field(result, "ok") is True, codes(result)
    fk = child_fk(result)
    assert [c.lower() for c in field(fk, "referenced_columns")] == ["email"]


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    child = (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: oid\n"
        "        type: bigint\n"
        "      - name: customer_name\n"
        "        type: string\n"
        "    primary_key: [oid]\n"
        "    foreign_keys:\n"
        "      - columns: [customer_name]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [name]\n"
    )
    result = compile_child(tmp_path, child)
    assert "E208" in codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e208 = [d for d in field(result, "diagnostics") if field(d, "code") == "E208"]
    assert all(field(d, "severity") == "error" for d in e208)


def test_column_count_mismatch_gives_e209(tmp_path):
    child = (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: oid\n"
        "        type: bigint\n"
        "      - name: a\n"
        "        type: bigint\n"
        "      - name: b\n"
        "        type: bigint\n"
        "    primary_key: [oid]\n"
        "    foreign_keys:\n"
        "      - columns: [a, b]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [id]\n"
    )
    result = compile_child(tmp_path, child)
    assert "E209" in codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e209 = [d for d in field(result, "diagnostics") if field(d, "code") == "E209"]
    assert all(field(d, "severity") == "error" for d in e209)