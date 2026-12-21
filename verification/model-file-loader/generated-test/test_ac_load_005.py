# hotdocs-criterion: sha256:2da5ef61ed75d741cba2d7522d6af7b3b22015e68288361344565f552bfb86d2
import importlib.util
import sys

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# A fake of the project-config dependency, matching its documented interface:
# every documented function, signature, dataclass field and error attribute.
FAKE_PROJECT_CONFIG_LINES = [
    "import os",
    "from dataclasses import dataclass, field",
    "",
    "",
    "class ConfigError(Exception):",
    "    def __init__(self, message, path=None):",
    "        self.path = path",
    "        self.message = message",
    "        if path is None:",
    "            text = message",
    "        else:",
    "            text = str(path) + ': ' + message",
    "        super().__init__(text)",
    "",
    "",
    "@dataclass",
    "class ProjectConfig:",
    "    name: str",
    "    version: str = '0.1.0'",
    "    project_dir: str = ''",
    "    profile: str = ''",
    "    model_paths: list = field(default_factory=lambda: ['models'])",
    "    fixture_paths: list = field(default_factory=lambda: ['fixtures'])",
    "    target_path: str = 'target'",
    "    packages_install_path: str = 'dmt_packages'",
    "    vars: dict = field(default_factory=dict)",
    "    cli_vars: dict = field(default_factory=dict)",
    "    defaults: dict = field(default_factory=lambda: dict(",
    "        schema=None, enforcement='auto', strict_constraints=False,",
    "        audit_schema=None))",
    "    models: dict = field(default_factory=dict)",
    "    lint: dict = field(default_factory=dict)",
    "    quoting: dict = field(default_factory=lambda: dict(identifier=False))",
    "    on_apply_start: list = field(default_factory=list)",
    "    on_apply_end: list = field(default_factory=list)",
    "",
    "",
    "@dataclass",
    "class TargetConfig:",
    "    profile_name: str",
    "    target_name: str",
    "    type: str",
    "    schema: str",
    "    database: object = None",
    "    threads: int = 4",
    "    credentials: dict = field(default_factory=dict)",
    "",
    "",
    "def load_project(project_dir, *, cli_vars=None):",
    "    project_dir = os.path.abspath(project_dir)",
    "    path = os.path.join(project_dir, 'dmt_project.yml')",
    "    if not os.path.isfile(path):",
    "        raise ConfigError('file not found', path)",
    "    name = None",
    "    with open(path, encoding='utf-8') as handle:",
    "        for line in handle:",
    "            if line.startswith('name:'):",
    "                name = line.split(':', 1)[1].strip()",
    "    if not name:",
    "        raise ConfigError('missing required key name', path)",
    "    return ProjectConfig(",
    "        name=name,",
    "        project_dir=project_dir,",
    "        profile=name,",
    "        cli_vars=dict(cli_vars or dict()),",
    "    )",
    "",
    "",
    "def find_profiles_dir(project_dir, *, profiles_dir=None):",
    "    candidates = [profiles_dir, project_dir]",
    "    for candidate in candidates:",
    "        if candidate and os.path.isfile(os.path.join(candidate, 'profiles.yml')):",
    "            return os.path.abspath(candidate)",
    "    return None",
    "",
    "",
    "def load_target(project, *, profiles_dir=None, target=None, repo_root=None):",
    "    return TargetConfig(",
    "        profile_name=project.profile,",
    "        target_name=target or 'dev',",
    "        type='duckdb',",
    "        schema='main',",
    "        database=None,",
    "        threads=4,",
    "        credentials=dict(path='dev.duckdb'),",
    "    )",
    "",
    "",
    "def render_text(text, *, project=None, target=None, source_name='<string>'):",
    "    return text",
    "",
    "",
    "def folder_config(project, package, rel_dir):",
    "    return dict()",
    "",
]

DUPLICATE_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    name: customers\n"
)


@pytest.fixture
def loaded(tmp_path):
    repo_root = tmp_path / "repo"
    dep_dir = repo_root / "gen" / "project-config"
    dep_dir.mkdir(parents=True)
    fake_path = dep_dir / "project_config.py"
    fake_path.write_text("\n".join(FAKE_PROJECT_CONFIG_LINES), encoding="utf-8")

    project_dir = tmp_path / "shop"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (models / "dup.yml").write_text(DUPLICATE_TEXT, encoding="utf-8")
    (models / "empty.yml").write_text("", encoding="utf-8")

    missing = object()
    previous = sys.modules.get("project_config", missing)
    try:
        project_config = load_module(str(fake_path), "project_config")
        project = project_config.load_project(str(project_dir))

        refs = model_file_loader.discover(project, repo_root=str(repo_root))
        by_rel = {field(ref, "rel_path"): ref for ref in refs}
        assert "models/dup.yml" in by_rel
        assert "models/empty.yml" in by_rel
        yield project, by_rel, str(repo_root)
    finally:
        if previous is missing:
            sys.modules.pop("project_config", None)
        else:
            sys.modules["project_config"] = previous


def test_duplicate_key_raises_load_error_with_line_of_second_occurrence(loaded):
    project, by_rel, repo_root = loaded
    ref = by_rel["models/dup.yml"]

    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(ref, project, repo_root=repo_root)

    err = excinfo.value
    assert err.line == 4
    assert err.message == "duplicate key name"
    assert str(err).endswith(":4: duplicate key name")


def test_empty_file_yields_data_none(loaded):
    project, by_rel, repo_root = loaded
    ref = by_rel["models/empty.yml"]

    doc = model_file_loader.load_file(ref, project, repo_root=repo_root)

    assert field(doc, "data") is None