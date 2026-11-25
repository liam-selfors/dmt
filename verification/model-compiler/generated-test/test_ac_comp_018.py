# hotdocs-criterion: sha256:8d07b7f1813fdc44e41727fe8784eb961604c7eeeac6b1358a1021486c91913d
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


MODEL_YAML = (
    "version: 1\n"
    "sources:\n"
    "  - name: erp\n"
    "    database: lake\n"
    "    schema: erp_raw\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns:\n"
    "          - name: region_id\n"
    "            type: int\n"
    "          - name: name\n"
    "            type: varchar(50)\n"
    "        primary_key: [region_id]\n"
)


def test_ac_comp_018_source_table_becomes_source_node(tmp_path):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "erp.yml").write_text(MODEL_YAML)

    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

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
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)
    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    uid = "source.shop.erp.regions"
    assert uid in nodes, list(nodes)
    node = nodes[uid]

    assert field(node, "unique_id") == uid
    assert field(node, "resource_type") == "source"
    assert field(node, "source_name") == "erp"
    assert field(node, "schema") == "erp_raw"
    assert field(node, "database") == "lake"
    assert field(node, "name") == "regions"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["region_id", "name"]
    assert [field(c, "type") for c in columns] == ["integer", "string(50)"]

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_regions"
    assert list(field(pk, "columns")) == ["region_id"]

    assert list(field(node, "foreign_keys")) == []