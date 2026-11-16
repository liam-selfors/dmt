import os
import types

import pytest

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_PROJECT_CONFIG = '''
class ConfigError(Exception):
    def __init__(self, message, path=None):
        super().__init__(message)
        self.path = path
        self.message = message

    def __str__(self):
        if self.path is None:
            return self.message
        return "%s: %s" % (self.path, self.message)


class ProjectConfig:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class TargetConfig:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def load_project(project_dir, *, cli_vars=None):
    import os
    return ProjectConfig(
        name="shop", version="0.1.0", project_dir=os.path.abspath(project_dir),
        profile="shop", model_paths=["models"], target_path="target",
        packages_install_path="dmt_packages", vars={}, cli_vars=dict(cli_vars or {}),
        defaults={"schema": None, "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": None},
        models={}, lint={}, quoting={"identifier": False},
        on_apply_start=[], on_apply_end=[],
    )


def find_profiles_dir(project_dir, *, profiles_dir=None):
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    return TargetConfig(
        profile_name="shop", target_name="dev", type="duckdb", schema="main",
        database=None, threads=4, credentials={"path": "dev.duckdb"},
    )


def render_text(text, *, project=None, target=None, source_name="<string>"):
    return text


def folder_config(project, package, rel_dir):
    return {}
'''


def _make_project(project_dir):
    return types.SimpleNamespace(
        name="shop", version="0.1.0", project_dir=str(project_dir),
        profile="shop", model_paths=["models"], target_path="target",
        packages_install_path="dmt_packages", vars={}, cli_vars={},
        defaults={"schema": None, "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": None},
        models={}, lint={}, quoting={"identifier": False},
        on_apply_start=[], on_apply_end=[],
    )


def _ref_for(refs, rel_path):
    for r in refs:
        if field(r, "rel_path") == rel_path:
            return r
    return None


@pytest.fixture
def setup(tmp_path):
    repo_root = tmp_path / "repo"
    fake_dir = repo_root / "gen" / "project-config"
    fake_dir.mkdir(parents=True)
    (fake_dir / "project_config.py").write_text(FAKE_PROJECT_CONFIG)

    proj = tmp_path / "proj"
    good_dir = proj / "models"
    good_dir.mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (good_dir / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
    )
    bad_sub = good_dir / "broken"
    bad_sub.mkdir()
    (bad_sub / "bad.yml").write_text("entities: [unclosed\n")
    return str(repo_root), proj, _make_project(proj)


def _get_ref(project, repo_root, proj, rel_path, rel_dir):
    refs = model_file_loader.discover(project, repo_root=repo_root)
    ref = _ref_for(refs, rel_path)
    if ref is None and hasattr(model_file_loader, "ModelFileRef"):
        ref = model_file_loader.ModelFileRef(
            "shop", os.path.join(str(proj), *rel_path.split("/")),
            rel_path, "models", rel_dir,
        )
    assert ref is not None, "discover did not return %s" % rel_path
    return ref


def test_positions_recorded_and_syntax_error_raises_loaderror(setup):
    repo_root, proj, project = setup

    ref = _get_ref(project, repo_root, proj, "models/customer.yml", "")
    doc = model_file_loader.load_file(ref, project, repo_root=repo_root)

    data = field(doc, "data")
    assert data["version"] == 1
    assert data["entities"][0]["columns"][0]["type"] == "bigint"

    positions = field(doc, "positions")
    assert positions["/version"] == 1
    assert positions["/entities/0/name"] == 3
    assert positions["/entities/0/columns/0/type"] == 6
    assert positions[""] == 1

    bad_ref = _get_ref(project, repo_root, proj, "models/broken/bad.yml", "broken")
    with pytest.raises(model_file_loader.LoadError) as excinfo:
        model_file_loader.load_file(bad_ref, project, repo_root=repo_root)
    err = excinfo.value
    assert isinstance(err.line, int) and not isinstance(err.line, bool)
    assert err.line >= 1
    assert err.message
    assert ":%d:" % err.line in str(err)