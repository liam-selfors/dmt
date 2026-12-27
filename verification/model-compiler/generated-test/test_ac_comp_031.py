# hotdocs-criterion: sha256:d375d9dfb3cd5fb1a7981b7366fb8f76b37c1026064cffe2420ff95d29f66bc7
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_candidates():
    found = []
    for start in (Path(model_compiler.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()):
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in found:
                found.append(p)
            g = p / "gen"
            if g.is_dir() and g not in found:
                found.append(g)
    return found


def dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = dep_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_project(tmp_path, name, model_text):
    proj = tmp_path / name
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: " + name + "\nconfig-version: 1\n")
    (proj / "models" / "t.yml").write_text(model_text)

    project_config = load_dep("project-config")
    model_file_loader = load_dep("model-file-loader")
    assert model_file_loader is not None, "model-file-loader not found"

    target_kwargs = dict(
        profile_name=name,
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    if project_config is not None:
        project = project_config.load_project(str(proj))
        target_cls = getattr(project_config, "TargetConfig", None)
        target = target_cls(**target_kwargs) if target_cls is not None else SimpleNamespace(**target_kwargs)
    else:
        project = SimpleNamespace(
            name=name, version="0.1.0", project_dir=str(proj), profile=name,
            model_paths=["models"], fixture_paths=["fixtures"], target_path="target",
            packages_install_path="dmt_packages", vars={}, cli_vars={},
            defaults={"schema": None, "enforcement": "auto", "strict_constraints": False,
                      "audit_schema": None, "constraint_validation": "immediate"},
            models={}, lint={}, quoting={"identifier": False},
            on_apply_start=[], on_apply_end=[], postgres={"extensions": []},
        )
        target = SimpleNamespace(**target_kwargs)

    refs = model_file_loader.discover(project)
    assert len(refs) == 1
    docs = [model_file_loader.load_file(refs[0], project, target=target)]
    return project, target, docs


BAD_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: c_oct10\n"
    "        type: integer\n"
    "        default: 010\n"
    "      - name: c_neg007\n"
    "        type: integer\n"
    "        default: -007\n"
    "      - name: c_dec005\n"
    "        type: decimal(10,2)\n"
    "        default: 00.5\n"
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_half\n"
    "        type: float64\n"
    "        default: 0.5\n"
    "      - name: c_null\n"
    "        type: integer\n"
    "        default: null\n"
)

GOOD_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_half\n"
    "        type: float64\n"
    "        default: 0.5\n"
    "      - name: c_null\n"
    "        type: integer\n"
    "        default: null\n"
)


def test_ac_comp_031_leading_zero_defaults(tmp_path):
    project, target, docs = make_project(tmp_path, "shop", BAD_MODEL)
    result = model_compiler.compile_documents(docs, project, target)
    diags = list(field(result, "diagnostics"))
    e215 = [d for d in diags if field(d, "code") == "E215"]

    for col in ("c_oct10", "c_neg007", "c_dec005"):
        hits = [d for d in e215 if ("column " + col + " ") in field(d, "message")]
        assert hits, "no E215 for " + col + ": " + repr([str(d) for d in diags])
        assert any(
            "whose leading zero YAML may read as octal" in field(d, "message") for d in hits
        ), repr([field(d, "message") for d in hits])

    oct_hits = [d for d in e215 if "column c_oct10 " in field(d, "message")]
    assert any("write it without the zero (10)" in field(d, "message") for d in oct_hits), repr(
        [field(d, "message") for d in oct_hits]
    )

    for col in ("c_zero", "c_half", "c_null"):
        assert not any(col in field(d, "message") for d in diags), repr([str(d) for d in diags])

    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_ac_comp_031_valid_defaults_compile(tmp_path):
    project, target, docs = make_project(tmp_path, "shop", GOOD_MODEL)
    result = model_compiler.compile_documents(docs, project, target)
    diags = list(field(result, "diagnostics"))
    for col in ("c_zero", "c_half", "c_null"):
        assert not any(col in field(d, "message") for d in diags), repr([str(d) for d in diags])
    assert not any(field(d, "code") == "E215" for d in diags), repr([str(d) for d in diags])
    assert field(result, "ok") is True, repr([str(d) for d in diags])

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]
    cols = {field(c, "name"): c for c in field(node, "columns")}

    assert field(cols["c_zero"], "default") == "0"
    assert field(cols["c_half"], "default") == "0.5"
    assert field(cols["c_null"], "default") is None
    assert not field(cols["c_null"], "default_sql")