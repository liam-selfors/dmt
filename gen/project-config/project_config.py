"""Project Config: loads dmt_project.yml and profiles.yml, renders Jinja,
and computes folder-scoped model config."""

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import jinja2
import yaml


__all__ = [
    "ConfigError",
    "ProjectConfig",
    "TargetConfig",
    "load_project",
    "find_profiles_dir",
    "load_target",
    "render_text",
    "folder_config",
]


class ConfigError(Exception):
    def __init__(self, message, path=None):
        self.path = path
        self.message = message
        super().__init__(str(self))

    def __str__(self):
        if self.path is None:
            return self.message
        return f"{self.path}: {self.message}"


@dataclass
class ProjectConfig:
    name: str
    version: str = "0.1.0"
    project_dir: str = ""
    profile: str = ""
    model_paths: list = field(default_factory=lambda: ["models"])
    fixture_paths: list = field(default_factory=lambda: ["fixtures"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = field(default_factory=dict)
    cli_vars: dict = field(default_factory=dict)
    defaults: dict = field(default_factory=dict)
    models: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    quoting: dict = field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = field(default_factory=list)
    on_apply_end: list = field(default_factory=list)


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object = None
    threads: int = 4
    credentials: dict = field(default_factory=dict)


_PROJECT_KEYS = (
    "name",
    "version",
    "config-version",
    "profile",
    "model-paths",
    "fixture-paths",
    "target-path",
    "packages-install-path",
    "vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on-apply-start",
    "on-apply-end",
)

_ENFORCEMENT = ("auto", "native", "informational", "test")
_CONSTRAINT_VALIDATION = ("immediate", "deferred")

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_SECRET_KEYS = (
    "password",
    "private_key",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
)

_ADAPTER_TYPES = (
    "snowflake",
    "bigquery",
    "redshift",
    "databricks",
    "sqlserver",
    "synapse",
    "fabric",
    "postgres",
    "oracle",
    "duckdb",
)

_FOLDER_KEYS = (
    "schema",
    "tags",
    "subject_area",
    "owner",
    "enabled",
    "enforcement",
    "meta",
)


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = Path(repo_root) / "gen" / slug
        if candidate.is_dir():
            base = candidate
    if base is None:
        base = _tool_root() / "gen" / slug

    module_file = base / f"{module_name}.py"
    search_locations = None
    if not module_file.is_file():
        module_file = base / module_name / "__init__.py"
        search_locations = [str(module_file.parent)]

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == module_file.resolve():
        return existing

    spec = importlib.util.spec_from_file_location(
        module_name, str(module_file), submodule_search_locations=search_locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Jinja rendering
# ---------------------------------------------------------------------------

def render_text(text, *, project=None, target=None, source_name="<string>"):
    cli_vars = {}
    project_vars = {}
    if project is not None:
        cli_vars = project.cli_vars
        project_vars = project.vars

    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is not None:
            return default
        raise ConfigError(f"environment variable {name} is not set", path=source_name)

    def var(name, default=None):
        if name in cli_vars:
            return cli_vars[name]
        if name in project_vars:
            return project_vars[name]
        if default is not None:
            return default
        raise ConfigError(f"undefined var {name}", path=source_name)

    context = {"env_var": env_var, "var": var}
    if target is not None:
        exposed = {
            k: v for k, v in target.credentials.items() if k not in _SECRET_KEYS
        }
        exposed["name"] = target.target_name
        exposed["type"] = target.type
        exposed["schema"] = target.schema
        exposed["database"] = target.database
        exposed["threads"] = target.threads
        exposed["profile_name"] = target.profile_name
        context["target"] = exposed

    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    try:
        return env.from_string(text).render(**context)
    except jinja2.TemplateError as exc:
        raise ConfigError(str(exc), path=source_name) from None


# ---------------------------------------------------------------------------
# dmt_project.yml
# ---------------------------------------------------------------------------

def _yaml_error_message(exc):
    problem = getattr(exc, "problem", None) or str(exc)
    mark = getattr(exc, "problem_mark", None)
    if mark is not None:
        return f"invalid YAML: {problem} at line {mark.line + 1}"
    return f"invalid YAML: {problem}"


def load_project(project_dir, *, cli_vars=None):
    abs_dir = os.path.abspath(project_dir)
    path = os.path.join(abs_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(f"no dmt_project.yml found in {project_dir}")

    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)
    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        raise ConfigError(_yaml_error_message(exc), path=path) from None

    if not isinstance(data, dict):
        raise ConfigError("top level of dmt_project.yml must be a mapping", path=path)

    for key in data:
        if key not in _PROJECT_KEYS:
            raise ConfigError(f"unknown key {key!r} in dmt_project.yml", path=path)

    name = data.get("name")
    if name is None:
        raise ConfigError("missing required key 'name'", path=path)
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"invalid project name {name!r}", path=path)

    config_version = data.get("config-version")
    if config_version is None:
        raise ConfigError("missing required key 'config-version'", path=path)
    if isinstance(config_version, bool) or config_version != 1:
        raise ConfigError(
            f"config-version must be 1, got {config_version!r}", path=path
        )

    def opt(key, default):
        value = data.get(key)
        return default if value is None else value

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }
    defaults.update(opt("defaults", {}))
    if defaults["enforcement"] not in _ENFORCEMENT:
        raise ConfigError(
            f"defaults.enforcement must be one of {', '.join(_ENFORCEMENT)}, "
            f"got {defaults['enforcement']!r}",
            path=path,
        )
    if defaults["constraint_validation"] not in _CONSTRAINT_VALIDATION:
        raise ConfigError(
            "defaults.constraint_validation must be one of "
            f"{', '.join(_CONSTRAINT_VALIDATION)}, "
            f"got {defaults['constraint_validation']!r}",
            path=path,
        )

    quoting = {"identifier": False}
    quoting.update(opt("quoting", {}))

    return ProjectConfig(
        name=name,
        version=opt("version", "0.1.0"),
        project_dir=abs_dir,
        profile=opt("profile", name),
        model_paths=opt("model-paths", ["models"]),
        fixture_paths=opt("fixture-paths", ["fixtures"]),
        target_path=opt("target-path", "target"),
        packages_install_path=opt("packages-install-path", "dmt_packages"),
        vars=opt("vars", {}),
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=opt("models", {}),
        lint=opt("lint", {}),
        quoting=quoting,
        on_apply_start=opt("on-apply-start", []),
        on_apply_end=opt("on-apply-end", []),
    )


# ---------------------------------------------------------------------------
# profiles.yml
# ---------------------------------------------------------------------------

def _has_profiles(directory):
    return (Path(directory) / "profiles.yml").is_file()


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if _has_profiles(profiles_dir):
            return str(profiles_dir)
        raise ConfigError(f"no profiles.yml found in {profiles_dir}")

    candidates = []
    env_dir = os.environ.get("DMT_PROFILES_DIR")
    if env_dir:
        candidates.append(env_dir)
    candidates.append(str(project_dir))
    home = Path.home()
    candidates.append(str(home / ".dmt"))
    candidates.append(str(home / ".dbt"))

    for candidate in candidates:
        if _has_profiles(candidate):
            return candidate
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError(
            "no profiles.yml found (searched DMT_PROFILES_DIR, the project "
            "directory, ~/.dmt and ~/.dbt)"
        )
    path = os.path.join(directory, "profiles.yml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, project=project, source_name=path)
    data = yaml.safe_load(rendered)
    profiles = data if isinstance(data, dict) else {}

    profile_name = project.profile
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise ConfigError(f"profile {profile_name} not found in profiles.yml", path=path)

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    if target_name is None:
        raise ConfigError(f"no target selected for profile {profile_name}", path=path)

    outputs = profile.get("outputs") or {}
    output = outputs.get(target_name)
    if not isinstance(output, dict):
        raise ConfigError(
            f"target {target_name} not found in profile {profile_name}", path=path
        )

    adapter_type = output.get("type")
    if adapter_type is None:
        raise ConfigError(f"target {target_name} has no type", path=path)
    if output.get("schema") is None:
        raise ConfigError(f"target {target_name} has no schema", path=path)
    if adapter_type not in _ADAPTER_TYPES:
        raise ConfigError(
            f"target {target_name} has invalid type {adapter_type!r}; "
            f"valid types: {', '.join(_ADAPTER_TYPES)}",
            path=path,
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }

    database = None
    for key in ("database", "project", "catalog", "dbname"):
        if output.get(key) is not None:
            database = output[key]
            break

    threads = output.get("threads")
    if threads is None:
        threads = 4

    logging_mod = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
    for key in _SECRET_KEYS:
        value = credentials.get(key)
        if value is None:
            continue
        if key == "keyfile_json" and not isinstance(value, str):
            secret = json.dumps(value)
        else:
            secret = str(value)
        logging_mod.register_secret(secret)

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter_type,
        schema=output["schema"],
        database=database,
        threads=threads,
        credentials=credentials,
    )


# ---------------------------------------------------------------------------
# Folder-scoped config
# ---------------------------------------------------------------------------

def folder_config(project, package, rel_dir):
    node = project.models.get(package)
    if not isinstance(node, dict):
        return {}

    levels = [node]
    if rel_dir:
        for segment in rel_dir.split("/"):
            child = node.get(segment)
            if not isinstance(child, dict):
                break
            node = child
            levels.append(node)

    result = {}
    for level in levels:
        for key, value in level.items():
            if not isinstance(key, str) or not key.startswith("+"):
                continue
            name = key[1:]
            if name not in _FOLDER_KEYS:
                raise ConfigError(f"unknown folder config key {key}")
            if name == "tags":
                tags = result.setdefault("tags", [])
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
            elif name == "meta":
                meta = result.setdefault("meta", {})
                meta.update(value)
            else:
                result[name] = value
    return result
