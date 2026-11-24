"""Dialect registry: maps every supported adapter type to its dialect.

The dialect component for an adapter type is loaded lazily (only when
``get_dialect`` is called for it) by file path, per the glossary's
"Dependency loading".
"""

import importlib.util
import os
import sys

__all__ = ["get_dialect", "adapter_types", "UnknownAdapterError"]


class UnknownAdapterError(ValueError):
    """Raised when ``get_dialect`` is given an unsupported adapter type."""


# adapter type -> (dependency slug, module name, variant)
_REGISTRY = {
    "postgres": ("dialect-postgres", "dialect_postgres", None),
    "duckdb": ("dialect-duckdb", "dialect_duckdb", None),
    "snowflake": ("dialect-snowflake", "dialect_snowflake", None),
    "bigquery": ("dialect-bigquery", "dialect_bigquery", None),
    "redshift": ("dialect-redshift", "dialect_redshift", None),
    "databricks": ("dialect-databricks", "dialect_databricks", None),
    "oracle": ("dialect-oracle", "dialect_oracle", None),
    "sqlserver": ("dialect-tsql", "dialect_tsql", "sqlserver"),
    "synapse": ("dialect-tsql", "dialect_tsql", "synapse"),
    "fabric": ("dialect-tsql", "dialect_tsql", "fabric"),
}


def adapter_types():
    """Return the ten supported adapter types, sorted."""
    return sorted(_REGISTRY)


def _tool_root():
    """Parent of the nearest directory named ``gen`` above this file."""
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _dependency_dir(slug, repo_root):
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(_tool_root(), "gen", slug)


def _load(slug, module_name, repo_root):
    directory = _dependency_dir(slug, repo_root)
    package_init = os.path.join(directory, module_name, "__init__.py")
    if os.path.isfile(package_init):
        path = package_init
        search = [os.path.dirname(package_init)]
    else:
        path = os.path.join(directory, module_name + ".py")
        search = None

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing

    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def get_dialect(adapter_type, *, quoting=False, repo_root=None):
    """Return the dialect for ``adapter_type``, loading its component lazily."""
    if adapter_type not in _REGISTRY:
        raise UnknownAdapterError(
            "unknown adapter type %r; expected one of: %s"
            % (adapter_type, ", ".join(adapter_types()))
        )
    slug, module_name, variant = _REGISTRY[adapter_type]
    module = _load(slug, module_name, repo_root)
    return module.dialect(variant, quoting=quoting, repo_root=repo_root)
