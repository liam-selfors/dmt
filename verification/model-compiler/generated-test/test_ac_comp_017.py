# hotdocs-criterion: sha256:7d3104bccd16d9ca8e489967dbc8d3a926df8b2b08ce0e046e087c5909884014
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
    existing = sys.modules.get(module_name)
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _entity_yaml(name, schema, index_name):
    return (
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        nullable: false\n"
        "    indexes:\n"
        "      - name: " + index_name + "\n"
        "        columns: [id]\n"
    )


def _compile(tmp_path, entities):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")

    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    body = "version: 1\nentities:\n" + "".join(
        _entity_yaml(n, s, i) for (n, s, i) in entities
    )
    (proj / "models" / "model.yml").write_text(body)

    project = project_config.load_project(str(proj))
    defaults = field(project, "defaults")
    defaults["schema"] = "main"
    defaults["audit_schema"] = "main"

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="main",
        database="db",
        threads=4,
        credentials={"host": "localhost", "user": "u", "port": 5432, "dbname": "db"},
    )

    docs = model_file_loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _e217(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E217"]


def test_same_schema_index_names_collide_once(tmp_path):
    result = _compile(
        tmp_path,
        [
            ("orders_a", "core", "ix_shared"),
            ("orders_b", "core", "ix_shared"),
            ("other_c", "sales", "ix_shared"),
            ("other_d", "finance", "ix_shared"),
        ],
    )
    diags = _e217(result)
    assert len(diags) == 1, [str(d) for d in field(result, "diagnostics")]
    d = diags[0]
    assert field(d, "severity") == "error"
    node = field(d, "node")
    if node is not None:
        assert node in ("entity.shop.orders_a", "entity.shop.orders_b")
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_different_schema_index_names_do_not_collide(tmp_path):
    result = _compile(
        tmp_path,
        [
            ("other_c", "sales", "ix_shared"),
            ("other_d", "finance", "ix_shared"),
        ],
    )
    assert _e217(result) == [], [str(d) for d in field(result, "diagnostics")]