# hotdocs-criterion: sha256:a93d34ab0c412fe593d22ac9e5929589eba0520719e70afcb5ccf135bbb579a1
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


def opt_field(value, name, default):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def find_gen():
    here = Path(model_compiler.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        if (p / "gen" / "model-file-loader").is_dir():
            return p / "gen"
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    raise AssertionError("cannot locate gen directory from " + repr(str(here)))


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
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


ALL_COLUMNS = [
    ("c_zero", "integer", "0"),
    ("c_dec", "decimal(10,2)", "0.10"),
    ("c_oct", "integer", "010"),
    ("c_exp", "float64", "1e-7"),
    ("c_true", "boolean", "TRUE"),
    ("c_false", "boolean", "false"),
    ("c_yes", "boolean", "yes"),
    ("c_under", "integer", "1_000"),
]

VALID_EXPECTED = {
    "c_zero": "0",
    "c_dec": "0.10",
    "c_oct": "010",
    "c_exp": "1e-7",
    "c_true": "true",
    "c_false": "false",
}


def make_project(root, columns):
    gen = find_gen()
    repo_root = str(gen.parent)
    project_config = load_dep(gen, "project-config")
    model_file_loader = load_dep(gen, "model-file-loader")

    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    models = root / "models"
    models.mkdir()
    lines = ["version: 1", "entities:", "  - name: t", "    columns:"]
    for name, typ, default in columns:
        lines.append("      - name: " + name)
        lines.append("        type: " + repr(typ).replace("'", '"'))
        lines.append("        default: " + default)
    (models / "t.yml").write_text("\n".join(lines) + "\n")

    project = project_config.load_project(str(root))
    target = project_config.load_target(project, profiles_dir=str(root), repo_root=repo_root)
    defaults = field(project, "defaults")
    if isinstance(defaults, dict) and defaults.get("schema") is None:
        defaults["schema"] = field(target, "schema")
    refs = model_file_loader.discover(project, repo_root=repo_root)
    assert len(refs) == 1, refs
    doc = model_file_loader.load_file(refs[0], project, target=target, repo_root=repo_root)
    return project, target, doc, repo_root


def find_entity_t(manifest):
    nodes = field(manifest, "nodes")
    for uid, node in nodes.items():
        if field(node, "name") == "t" and field(node, "resource_type") == "entity":
            return node
    raise AssertionError("entity t not in manifest: " + repr(list(nodes)))


def test_ac_comp_028_valid_defaults_keep_source_text(tmp_path):
    cols = [c for c in ALL_COLUMNS if c[0] in VALID_EXPECTED]
    project, target, doc, repo_root = make_project(tmp_path / "valid", cols)
    result = model_compiler.compile_documents([doc], project, target, repo_root=repo_root)
    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    node = find_entity_t(manifest)
    got = {}
    for col in field(node, "columns"):
        got[field(col, "name")] = col
    for name, expected in VALID_EXPECTED.items():
        assert name in got, name
        col = got[name]
        assert field(col, "default") == expected, (name, field(col, "default"))
        assert opt_field(col, "default_sql", False) is False, name


def test_ac_comp_028_yes_and_underscore_give_e215(tmp_path):
    project, target, doc, repo_root = make_project(tmp_path / "all", ALL_COLUMNS)
    result = model_compiler.compile_documents([doc], project, target, repo_root=repo_root)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    e215 = [d for d in diags if field(d, "code") == "E215"]
    assert len(e215) == 2, [str(d) for d in diags]
    yes_diags = [
        d for d in e215
        if "which YAML reads as a boolean; quote it" in field(d, "message")
    ]
    assert len(yes_diags) == 1, [str(d) for d in e215]
    assert "c_yes" in field(yes_diags[0], "message")
    other = [d for d in e215 if d is not yes_diags[0]]
    assert len(other) == 1
    assert "which YAML reads as a boolean" not in field(other[0], "message")
    for d in diags:
        if field(d, "severity") == "error":
            assert field(d, "code") == "E215", str(d)