# hotdocs-criterion: sha256:f4808c4b3f01f734dd5d9b991b0d70075483d9b428ffc4d39f38a3b295928c3c
"""AC-COMP-018: source tables become `source` nodes with parsed column
types and their declared primary key (named pk_<table>)."""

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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def load_dep(slug):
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


MODEL_YAML = (
    "version: 1\n"
    "sources:\n"
    "  - name: erp\n"
    "    schema: erp_raw\n"
    "    database: lake\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns:\n"
    "          - name: region_id\n"
    "            type: int\n"
    "          - name: name\n"
    "            type: varchar(50)\n"
    "        primary_key: [region_id]\n"
)


def test_ac_comp_018_source_table_node(tmp_path):
    project_config = load_dep("project-config")
    model_file_loader = load_dep("model-file-loader")

    proj_dir = tmp_path / "shop"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (proj_dir / "models" / "erp.yml").write_text(MODEL_YAML, encoding="utf-8")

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

    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = field(result, "diagnostics")
    assert result.ok, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    uid = "source.shop.erp.regions"
    assert uid in nodes, sorted(nodes)
    node = nodes[uid]

    assert field(node, "resource_type") == "source"
    assert field(node, "source_name") == "erp"
    assert field(node, "schema") == "erp_raw"
    assert field(node, "database") == "lake"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["region_id", "name"]
    assert [str(field(c, "type")) for c in columns] == ["integer", "string(50)"]

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_regions"
    assert list(field(pk, "columns")) == ["region_id"]