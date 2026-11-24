# hotdocs-criterion: sha256:2fb4efc4bb87db80f80619d8bb4c9311e1538480b8e9680d252e67048725d33d
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_registry


FAKES = {
    "dialect-postgres": "postgres",
    "dialect-duckdb": "duckdb",
    "dialect-snowflake": "snowflake",
    "dialect-bigquery": "bigquery",
    "dialect-redshift": "redshift",
    "dialect-databricks": "databricks",
    "dialect-oracle": "oracle",
    "dialect-tsql": "tsql",
}

PACKAGE_SLUGS = {"dialect-oracle"}

FAKE_MODULE_NAMES = [slug.replace("-", "_") for slug in FAKES]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def fake_source(slug, name, log_path):
    return (
        "with open(" + repr(str(log_path)) + ", 'a') as _f:\n"
        "    _f.write(" + repr(slug) + " + '\\n')\n"
        "\n"
        "\n"
        "class FakeDialect:\n"
        "    def __init__(self, variant, quoting, repo_root):\n"
        "        self.slug = " + repr(slug) + "\n"
        "        self.name = " + repr(name) + "\n"
        "        self.fake = True\n"
        "        self.variant = variant\n"
        "        self.quoting = quoting\n"
        "        self.repo_root = repo_root\n"
        "\n"
        "\n"
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    return FakeDialect(variant, quoting, repo_root)\n"
    )


def write_fakes(root):
    log_path = root / "loads.txt"
    for slug, name in FAKES.items():
        module_name = slug.replace("-", "_")
        base = root / "gen" / slug
        if slug in PACKAGE_SLUGS:
            target = base / module_name / "__init__.py"
        else:
            target = base / (module_name + ".py")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(fake_source(slug, name, log_path))
    return log_path


def read_loads(log_path):
    if not log_path.is_file():
        return []
    return [line for line in log_path.read_text().splitlines() if line]


@pytest.fixture
def clean_modules():
    saved = {}
    for name in FAKE_MODULE_NAMES:
        if name in sys.modules:
            saved[name] = sys.modules[name]
    for name in FAKE_MODULE_NAMES:
        sys.modules.pop(name, None)
    try:
        yield
    finally:
        for name in FAKE_MODULE_NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def test_loader_reuse_and_package_form(tmp_path, clean_modules):
    log_path = write_fakes(tmp_path)

    first = dialect_registry.get_dialect("postgres", repo_root=str(tmp_path))
    second = dialect_registry.get_dialect("postgres", repo_root=str(tmp_path))
    oracle = dialect_registry.get_dialect("oracle", repo_root=str(tmp_path))

    assert field(first, "quoting") is False
    assert field(second, "quoting") is False
    assert field(first, "slug") == "dialect-postgres"
    assert field(oracle, "slug") == "dialect-oracle"

    loads = read_loads(log_path)
    assert loads.count("dialect-postgres") == 1, loads
    assert loads.count("dialect-oracle") == 1, loads

    expected = (
        tmp_path / "gen" / "dialect-oracle" / "dialect_oracle" / "__init__.py"
    ).resolve()
    assert Path(sys.modules["dialect_oracle"].__file__).resolve() == expected


def test_foreign_module_under_same_name_is_not_reused(tmp_path, clean_modules):
    log_path = write_fakes(tmp_path)

    other_path = tmp_path / "other" / "dialect_postgres.py"
    other_path.parent.mkdir(parents=True, exist_ok=True)
    other_path.write_text(
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    raise RuntimeError('wrong module used')\n"
    )
    load_module(str(other_path), "dialect_postgres")

    result = dialect_registry.get_dialect("postgres", repo_root=str(tmp_path))

    assert field(result, "fake") is True
    assert field(result, "slug") == "dialect-postgres"
    assert field(result, "quoting") is False
    assert read_loads(log_path).count("dialect-postgres") == 1

    expected = (
        tmp_path / "gen" / "dialect-postgres" / "dialect_postgres.py"
    ).resolve()
    assert Path(sys.modules["dialect_postgres"].__file__).resolve() == expected


def test_tool_root_fallback(tmp_path, clean_modules):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not (empty / "gen").exists()

    with_root = dialect_registry.get_dialect("duckdb", repo_root=str(empty))
    without_root = dialect_registry.get_dialect("duckdb")

    assert field(with_root, "name") == "duckdb"
    assert field(without_root, "name") == "duckdb"