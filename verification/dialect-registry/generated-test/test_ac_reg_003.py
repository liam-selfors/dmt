# hotdocs-criterion: sha256:0bbfea054895c2e564451b4b31666e973649fcf8e8612ddb193037587f940a59
"""AC-REG-003 (covers R-REG-001): dependency loading of dialect modules by
get_dialect: loaded only when called, executed once, package shape honoured,
stale sys.modules entries from other files replaced, tool-root fallback."""

import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_registry


FAKES = {
    "postgres": "dialect-postgres",
    "duckdb": "dialect-duckdb",
    "snowflake": "dialect-snowflake",
    "bigquery": "dialect-bigquery",
    "redshift": "dialect-redshift",
    "databricks": "dialect-databricks",
    "oracle": "dialect-oracle",
    "tsql": "dialect-tsql",
}

FAKE_MODULE_NAMES = [slug.replace("-", "_") for slug in FAKES.values()]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def fake_source(name, slug, loads_path):
    return (
        "with open(" + repr(str(loads_path)) + ", 'a') as _fh:\n"
        "    _fh.write(" + repr(slug) + " + '\\n')\n"
        "\n"
        "\n"
        "class FakeDialect:\n"
        "    def __init__(self, variant, quoting, repo_root):\n"
        "        self.name = " + repr(name) + "\n"
        "        self.variant = variant\n"
        "        self.quoting = quoting\n"
        "        self.repo_root = repo_root\n"
        "\n"
        "\n"
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    return FakeDialect(variant, quoting, repo_root)\n"
    )


def write_fakes(root):
    loads = root / "loads.txt"
    for name, slug in FAKES.items():
        module_name = slug.replace("-", "_")
        base = root / "gen" / slug
        if slug == "dialect-oracle":
            pkg = base / module_name
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text(fake_source(name, slug, loads))
        else:
            base.mkdir(parents=True)
            (base / (module_name + ".py")).write_text(
                fake_source(name, slug, loads)
            )
    return loads


def read_loads(loads):
    if not loads.exists():
        return []
    return [line for line in loads.read_text().splitlines() if line.strip()]


def dialect_name(d):
    try:
        return field(d, "name")
    except (KeyError, AttributeError):
        pass
    caps = field(d, "capabilities")
    if callable(caps):
        caps = caps()
    return field(caps, "dialect")


@pytest.fixture
def clean_modules():
    saved = {n: sys.modules[n] for n in FAKE_MODULE_NAMES if n in sys.modules}
    for n in FAKE_MODULE_NAMES:
        sys.modules.pop(n, None)
    try:
        yield
    finally:
        for n in FAKE_MODULE_NAMES:
            sys.modules.pop(n, None)
        sys.modules.update(saved)


def test_loaded_once_and_package_shape(tmp_path, clean_modules):
    root = tmp_path / "repo"
    root.mkdir()
    loads = write_fakes(root)

    assert read_loads(loads) == []

    r1 = dialect_registry.get_dialect("postgres", repo_root=str(root))
    r2 = dialect_registry.get_dialect("postgres", repo_root=str(root))
    dialect_registry.get_dialect("oracle", repo_root=str(root))

    assert field(r1, "quoting") is False
    assert field(r2, "quoting") is False

    lines = read_loads(loads)
    assert lines.count("dialect-postgres") == 1
    assert lines.count("dialect-oracle") == 1

    oracle_mod = sys.modules["dialect_oracle"]
    expected = root / "gen" / "dialect-oracle" / "dialect_oracle" / "__init__.py"
    assert Path(oracle_mod.__file__).resolve() == expected.resolve()


def test_stale_module_from_other_file_is_replaced(tmp_path, clean_modules):
    root = tmp_path / "repo"
    root.mkdir()
    loads = write_fakes(root)

    other = tmp_path / "other"
    other.mkdir()
    other_file = other / "dialect_postgres.py"
    other_file.write_text(
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    raise RuntimeError('stale dialect_postgres used')\n"
    )
    load_module(str(other_file), "dialect_postgres")
    assert Path(sys.modules["dialect_postgres"].__file__).resolve() == other_file.resolve()

    result = dialect_registry.get_dialect("postgres", repo_root=str(root))

    assert field(result, "name") == "postgres"
    assert field(result, "quoting") is False
    assert read_loads(loads).count("dialect-postgres") == 1

    expected = root / "gen" / "dialect-postgres" / "dialect_postgres.py"
    assert Path(sys.modules["dialect_postgres"].__file__).resolve() == expected.resolve()


def test_falls_back_to_tool_root(tmp_path, clean_modules):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not (empty / "gen").exists()

    d1 = dialect_registry.get_dialect("duckdb", repo_root=str(empty))
    d2 = dialect_registry.get_dialect("duckdb")

    assert dialect_name(d1) == "duckdb"
    assert dialect_name(d2) == "duckdb"