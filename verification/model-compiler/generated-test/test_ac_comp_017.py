# hotdocs-criterion: sha256:abd7d1f69436c770a9dfcbbd12c78fd2ce3f5e01b6b75c7b580d5f90f38ea536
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


def _entity_yaml(name, schema):
    return (
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: label\n"
        "        type: string\n"
        "    indexes:\n"
        "      - name: ix_shared\n"
        "        columns: [label]\n"
    )


def _compile(tmp_path, sub, entities):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    project_dir = tmp_path / sub
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    body = "version: 1\nentities:\n"
    for name, schema in entities:
        body = body + _entity_yaml(name, schema)
    (project_dir / "models" / "model.yml").write_text(body)

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="core",
        database="db",
        threads=4,
        credentials={"host": "localhost", "user": "u", "port": 5432, "dbname": "db"},
    )
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "core"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "core"

    docs = model_file_loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_ac_comp_017_constraint_names_unique_per_schema(tmp_path):
    same_schema = _compile(tmp_path, "same", [("a", "core"), ("b", "core")])
    same_codes = _codes(same_schema)
    assert same_codes.count("E217") == 1, [str(d) for d in field(same_schema, "diagnostics")]

    diff_schema = _compile(tmp_path, "diff", [("c", "s1"), ("d", "s2")])
    diff_codes = _codes(diff_schema)
    assert diff_codes.count("E217") == 0, [str(d) for d in field(diff_schema, "diagnostics")]