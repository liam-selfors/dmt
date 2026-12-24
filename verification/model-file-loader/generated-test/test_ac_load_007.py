# hotdocs-criterion: sha256:f23bc4a07fe7d2b70723ffad4a31d1c14a77d49de2a7a2fcae361cdd7b913a4d
import importlib.util
import sys
from pathlib import Path

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config():
    gen = next(
        p for p in Path(model_file_loader.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def test_ac_load_007_yaml_11_values_and_scalar_texts(tmp_path):
    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    lines = [
        "version: 1",
        "entities:",
        "  - name: t",
        "    columns:",
        "      - {name: a, type: integer, default: 010}",
        "      - {name: b, type: decimal(5,2), default: 0.10}",
        "      - {name: c, type: boolean, default: yes}",
        "      - {name: d, type: string, default: '7'}",
    ]
    (models_dir / "t.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))

    refs = model_file_loader.discover(project)
    assert len(refs) == 1
    ref = refs[0]

    doc = model_file_loader.load_file(ref, project)

    data = field(doc, "data")
    columns = data["entities"][0]["columns"]
    defaults = [col["default"] for col in columns]

    assert defaults[0] == 8
    assert isinstance(defaults[0], int) and not isinstance(defaults[0], bool)
    assert defaults[1] == 0.1
    assert isinstance(defaults[1], float)
    assert defaults[2] is True
    assert defaults[3] == "7"
    assert isinstance(defaults[3], str)

    scalar_texts = field(doc, "scalar_texts")
    assert dict(scalar_texts) == {
        "/version": "1",
        "/entities/0/columns/0/default": "010",
        "/entities/0/columns/1/default": "0.10",
        "/entities/0/columns/2/default": "yes",
    }