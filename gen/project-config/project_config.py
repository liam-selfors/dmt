"""Project Config: loads dmt_project.yml and profiles.yml targets, renders
Jinja in configuration and model text, and computes folder-scoped config."""

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import jinja2
import yaml
from jinja2.sandbox import ImmutableSandboxedEnvironment


ADAPTER_TYPES = [
    "snowflake", "bigquery", "redshift", "databricks", "sqlserver",
    "synapse", "fabric", "postgres", "oracle", "duckdb",
]

SECRET_KEYS = (
    "password", "private_key", "private_key_passphrase", "token",
    "client_secret", "keyfile_json",
)

PROJECT_KEYS = (
    "name", "version", "config-version", "profile", "model-paths",
    "fixture-paths", "target-path", "packages-install-path", "vars",
    "defaults", "models", "lint", "quoting", "on-apply-start", "on-apply-end",
)

ENFORCEMENT_MODES = ("auto", "native", "informational", "test")
CONSTRAINT_VALIDATION_MODES = ("immediate", "deferred")

FOLDER_CONFIG_KEYS = (
    "schema", "tags", "subject_area", "owner", "enabled", "enforcement", "meta",
)

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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
    version: str
    project_dir: str
    profile: str
    model_paths: list
    fixture_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    file_path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(file_path):
        file_path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(file_path)]
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Jinja rendering


def _target_context(target):
    ctx = {k: v for k, v in target.credentials.items() if k not in SECRET_KEYS}
    ctx.update({
        "name": target.target_name,
        "type": target.type,
        "schema": target.schema,
        "database": target.database,
        "threads": target.threads,
        "profile_name": target.profile_name,
    })
    return ctx


def render_text(text, *, project=None, target=None, source_name="<string>"):
    scopes = []
    if project is not None:
        scopes = [project.cli_vars, project.vars]

    def env_var(name, default=None):
        value = os.environ.get(name, default)
        if value is None:
            raise ConfigError(f"environment variable {name} is not set", source_name)
        return value

    def var(name, default=None):
        for scope in scopes:
            if name in scope:
                return scope[name]
        if default is None:
            raise ConfigError(f"undefined var {name}", source_name)
        return default

    context = {"env_var": env_var, "var": var}
    if target is not None:
        context["target"] = _target_context(target)

    env = ImmutableSandboxedEnvironment(
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    env.globals.clear()
    try:
        return env.from_string(text).render(context)
    except jinja2.TemplateError as exc:
        raise ConfigError(str(exc), source_name) from None


# ---------------------------------------------------------------------------
# dmt_project.yml


def _parse_yaml(text, path):
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML: {exc}", path) from None


def _or_default(data, key, default):
    value = data.get(key)
    if value is None:
        return default
    return value


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(f"no dmt_project.yml found in {project_dir}")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    data = _parse_yaml(render_text(text, source_name=path), path)

    if not isinstance(data, dict):
        raise ConfigError("top level of dmt_project.yml must be a mapping", path)
    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(f"unknown key {key} in dmt_project.yml", path)

    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"name is missing or not a valid name: {name!r}", path)

    config_version = data.get("config-version")
    if type(config_version) is not int or config_version != 1:
        raise ConfigError("config-version must be 1", path)

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }
    defaults.update(_or_default(data, "defaults", {}))
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            f"defaults.enforcement must be one of {', '.join(ENFORCEMENT_MODES)}",
            path,
        )
    if defaults["constraint_validation"] not in CONSTRAINT_VALIDATION_MODES:
        raise ConfigError(
            "defaults.constraint_validation must be one of "
            f"{', '.join(CONSTRAINT_VALIDATION_MODES)}",
            path,
        )

    quoting = {"identifier": False}
    quoting.update(_or_default(data, "quoting", {}))

    return ProjectConfig(
        name=name,
        version=_or_default(data, "version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
        profile=_or_default(data, "profile", name),
        model_paths=_or_default(data, "model-paths", ["models"]),
        fixture_paths=_or_default(data, "fixture-paths", ["fixtures"]),
        target_path=_or_default(data, "target-path", "target"),
        packages_install_path=_or_default(data, "packages-install-path", "dmt_packages"),
        vars=_or_default(data, "vars", {}),
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=_or_default(data, "models", {}),
        lint=_or_default(data, "lint", {}),
        quoting=quoting,
        on_apply_start=_or_default(data, "on-apply-start", []),
        on_apply_end=_or_default(data, "on-apply-end", []),
    )


# ---------------------------------------------------------------------------
# profiles.yml


def _has_profiles(directory):
    return os.path.isfile(os.path.join(directory, "profiles.yml"))


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if _has_profiles(profiles_dir):
            return profiles_dir
        raise ConfigError(f"no profiles.yml found in {profiles_dir}")
    home = Path.home()
    candidates = [
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        str(home / ".dmt"),
        str(home / ".dbt"),
    ]
    for directory in candidates:
        if directory and _has_profiles(directory):
            return directory
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError("no profiles.yml found")
    path = os.path.join(directory, "profiles.yml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    data = _parse_yaml(render_text(text, project=project, source_name=path), path)

    profile_name = project.profile
    profile = data.get(profile_name) if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        raise ConfigError(f"profile {profile_name} not found in profiles.yml", path)

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs")
    output = outputs.get(target_name) if isinstance(outputs, dict) else None
    if not isinstance(output, dict):
        raise ConfigError(
            f"target {target_name} not found in profile {profile_name}", path
        )

    for key in ("type", "schema"):
        if key not in output:
            raise ConfigError(
                f"target {target_name} of profile {profile_name} is missing {key}",
                path,
            )
    if output["type"] not in ADAPTER_TYPES:
        raise ConfigError(
            f"target {target_name} of profile {profile_name} has unknown type "
            f"{output['type']}; valid types are {', '.join(ADAPTER_TYPES)}",
            path,
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }
    database = next(
        (output[k] for k in ("database", "project", "catalog", "dbname") if k in output),
        None,
    )

    dmt_logging = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            if not isinstance(value, str):
                value = json.dumps(value)
            dmt_logging.register_secret(value)

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=output["type"],
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# ---------------------------------------------------------------------------
# Folder-scoped config


def folder_config(project, package, rel_dir):
    result = {}
    segments = [s for s in rel_dir.split("/") if s]
    node = project.models
    for key in [package] + segments:
        node = node.get(key)
        if not isinstance(node, dict):
            break
        for raw_key, value in node.items():
            if not isinstance(raw_key, str) or not raw_key.startswith("+"):
                continue
            name = raw_key[1:]
            if name not in FOLDER_CONFIG_KEYS:
                raise ConfigError(f"unknown folder config key {raw_key}")
            if name == "tags":
                tags = result.setdefault("tags", [])
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
            elif name == "meta":
                result["meta"] = {**result.get("meta", {}), **value}
            else:
                result[name] = value
    return result
