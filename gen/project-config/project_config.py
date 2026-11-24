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


ADAPTER_TYPES = (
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

SECRET_KEYS = (
    "password",
    "private_key",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
)

PROJECT_KEYS = (
    "name",
    "version",
    "config-version",
    "profile",
    "model-paths",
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

ENFORCEMENT_MODES = ("auto", "native", "informational", "test")

FOLDER_CONFIG_KEYS = (
    "schema",
    "tags",
    "subject_area",
    "owner",
    "enabled",
    "enforcement",
    "meta",
)

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(Exception):
    def __init__(self, message, path=None):
        self.path = path
        self.message = message
        super().__init__(message)

    def __str__(self):
        if self.path is None:
            return self.message
        return f"{self.path}: {self.message}"


@dataclass
class ProjectConfig:
    name: str = None
    version: str = "0.1.0"
    project_dir: str = None
    profile: str = None
    model_paths: list = field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = field(default_factory=dict)
    cli_vars: dict = field(default_factory=dict)
    defaults: dict = field(
        default_factory=lambda: {
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        }
    )
    models: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    quoting: dict = field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = field(default_factory=list)
    on_apply_end: list = field(default_factory=list)


@dataclass
class TargetConfig:
    profile_name: str = None
    target_name: str = None
    type: str = None
    schema: str = None
    database: str = None
    threads: int = 4
    credentials: dict = field(default_factory=dict)


# ---------------------------------------------------------------- rendering


def render_text(text, *, project=None, target=None, source_name="<string>"):
    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is None:
            if default is None:
                raise ConfigError(f"environment variable {name} is not set", source_name)
            return default
        return value

    def var(name, default=None):
        sources = [project.cli_vars, project.vars] if project is not None else []
        for source in sources:
            if name in source:
                return source[name]
        if default is not None:
            return default
        raise ConfigError(f"undefined var {name}", source_name)

    context = {"env_var": env_var, "var": var}
    if target is not None:
        exposed = {k: v for k, v in target.credentials.items() if k not in SECRET_KEYS}
        exposed.update(
            {
                "name": target.target_name,
                "type": target.type,
                "schema": target.schema,
                "database": target.database,
                "threads": target.threads,
                "profile_name": target.profile_name,
            }
        )
        context["target"] = exposed

    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    try:
        return env.from_string(text).render(**context)
    except ConfigError:
        raise
    except jinja2.TemplateError as exc:
        raise ConfigError(exc.message, source_name)


# ------------------------------------------------------------------ project


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(f"no dmt_project.yml found in {project_dir}")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)
    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML: {exc}", path)
    if not isinstance(data, dict):
        raise ConfigError("top level of dmt_project.yml must be a mapping", path)

    name = data.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ConfigError("name is missing or not a valid name", path)

    config_version = data.get("config-version")
    if type(config_version) is not int or config_version != 1:
        raise ConfigError("config-version must be 1", path)

    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(f"unknown key {key}", path)

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
    }
    defaults.update(data.get("defaults") or {})
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            f"defaults.enforcement must be one of {', '.join(ENFORCEMENT_MODES)}",
            path,
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting") or {})

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
        profile=data.get("profile", name),
        model_paths=list(data.get("model-paths", ["models"])),
        target_path=data.get("target-path", "target"),
        packages_install_path=data.get("packages-install-path", "dmt_packages"),
        vars=dict(data.get("vars") or {}),
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=dict(data.get("models") or {}),
        lint=dict(data.get("lint") or {}),
        quoting=quoting,
        on_apply_start=list(data.get("on-apply-start") or []),
        on_apply_end=list(data.get("on-apply-end") or []),
    )


# ----------------------------------------------------------------- profiles


def _has_profiles(directory):
    return os.path.isfile(os.path.join(directory, "profiles.yml"))


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if _has_profiles(profiles_dir):
            return str(profiles_dir)
        raise ConfigError(f"no profiles.yml found in {profiles_dir}")
    candidates = []
    env_dir = os.environ.get("DMT_PROFILES_DIR")
    if env_dir:
        candidates.append(env_dir)
    home = Path.home()
    candidates.extend([str(project_dir), str(home / ".dmt"), str(home / ".dbt")])
    for candidate in candidates:
        if _has_profiles(candidate):
            return str(candidate)
    return None


def _tool_root():
    here = Path(os.path.abspath(__file__))
    return str(next(p.parent for p in here.parents if p.name == "gen"))


def _load_logging(repo_root):
    base = os.path.join(repo_root, "gen", "dmt-logging") if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", "dmt-logging")
    flat = os.path.join(base, "dmt_logging.py")
    if os.path.isfile(flat):
        file_path = flat
        search = None
    else:
        file_path = os.path.join(base, "dmt_logging", "__init__.py")
        search = [os.path.dirname(file_path)]
    file_path = os.path.abspath(file_path)
    existing = sys.modules.get("dmt_logging")
    if existing is not None and os.path.abspath(getattr(existing, "__file__", "") or "") == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(
        "dmt_logging", file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["dmt_logging"] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError("no profiles.yml found")
    path = os.path.join(directory, "profiles.yml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, project=project, source_name=path)
    profiles = yaml.safe_load(rendered) or {}

    profile_name = project.profile
    if profile_name not in profiles:
        raise ConfigError(f"profile {profile_name} not found in profiles.yml", path)
    profile = profiles[profile_name] or {}

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    if target_name not in outputs:
        raise ConfigError(
            f"target {target_name} not found in profile {profile_name}", path
        )
    output = outputs[target_name] or {}

    for key in ("type", "schema"):
        if key not in output:
            raise ConfigError(f"target {target_name} is missing {key}", path)
    adapter_type = output["type"]
    if adapter_type not in ADAPTER_TYPES:
        raise ConfigError(
            f"unknown adapter type {adapter_type}; valid types: {', '.join(ADAPTER_TYPES)}",
            path,
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }
    database = None
    for key in ("database", "project", "catalog", "dbname"):
        if key in output:
            database = output[key]
            break

    logging_module = _load_logging(repo_root)
    register_secret = _get(logging_module, "register_secret")
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            if isinstance(value, str):
                secret = value
            elif key == "keyfile_json":
                secret = json.dumps(value)
            else:
                secret = str(value)
            register_secret(secret)

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter_type,
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# ------------------------------------------------------------ folder config


def folder_config(project, package, rel_dir):
    result = {}
    segments = rel_dir.split("/") if rel_dir else []
    node = project.models.get(package)
    while isinstance(node, dict):
        for key, value in node.items():
            if not key.startswith("+"):
                continue
            name = key[1:]
            if name not in FOLDER_CONFIG_KEYS:
                raise ConfigError(f"unknown folder config key {key}")
            if name == "tags":
                tags = result.setdefault("tags", [])
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
            elif name == "meta":
                result.setdefault("meta", {}).update(value)
            else:
                result[name] = value
        if not segments:
            break
        node = node.get(segments.pop(0))
    return result
