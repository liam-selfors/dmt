"""Project Config: loads dmt_project.yml and profiles.yml targets, renders
Jinja configuration text, and computes folder-scoped model config."""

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

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(Exception):
    def __init__(self, message, path=None):
        self.path = path
        self.message = message
        super().__init__(str(self))

    def __str__(self):
        if self.path is None:
            return self.message
        return "%s: %s" % (self.path, self.message)


@dataclass
class ProjectConfig:
    name: str
    version: str = "0.1.0"
    project_dir: str = ""
    profile: str = ""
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
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object = None
    threads: int = 4
    credentials: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# Jinja rendering
# --------------------------------------------------------------------------


def _target_context(target):
    ctx = {
        k: v for k, v in target.credentials.items() if k not in SECRET_KEYS
    }
    ctx.update(
        {
            "name": target.target_name,
            "type": target.type,
            "schema": target.schema,
            "database": target.database,
            "threads": target.threads,
            "profile_name": target.profile_name,
        }
    )
    return ctx


def render_text(text, *, project=None, target=None, source_name="<string>"):
    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is None:
            raise ConfigError("environment variable %s is not set" % name)
        return default

    def var(name, default=None):
        if project is not None:
            if name in project.cli_vars:
                return project.cli_vars[name]
            if name in project.vars:
                return project.vars[name]
        if default is None:
            raise ConfigError("undefined var %s" % name)
        return default

    context = {"env_var": env_var, "var": var}
    if target is not None:
        context["target"] = _target_context(target)

    env = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)
    try:
        return env.from_string(text).render(**context)
    except jinja2.TemplateError as exc:
        raise ConfigError(str(exc), path=source_name)


# --------------------------------------------------------------------------
# dmt_project.yml
# --------------------------------------------------------------------------


def load_project(project_dir, *, cli_vars=None):
    abs_dir = os.path.abspath(project_dir)
    path = os.path.join(abs_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError("no dmt_project.yml found in %s" % project_dir)

    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)

    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc)
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            problem = "%s at line %d" % (problem, mark.line + 1)
        raise ConfigError("invalid YAML: %s" % problem, path=path)

    if not isinstance(data, dict):
        raise ConfigError("top level must be a mapping", path=path)

    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError("name is missing or not a valid name", path=path)

    config_version = data.get("config-version")
    if type(config_version) is not int or config_version != 1:
        raise ConfigError("config-version must be 1", path=path)

    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError("unknown key %s" % key, path=path)

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
    }
    defaults.update(data.get("defaults") or {})
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            "defaults.enforcement must be one of %s" % ", ".join(ENFORCEMENT_MODES),
            path=path,
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting") or {})

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=abs_dir,
        profile=data.get("profile", name),
        model_paths=data.get("model-paths", ["models"]),
        target_path=data.get("target-path", "target"),
        packages_install_path=data.get("packages-install-path", "dmt_packages"),
        vars=data.get("vars") or {},
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=data.get("models") or {},
        lint=data.get("lint") or {},
        quoting=quoting,
        on_apply_start=data.get("on-apply-start") or [],
        on_apply_end=data.get("on-apply-end") or [],
    )


# --------------------------------------------------------------------------
# profiles.yml
# --------------------------------------------------------------------------


def _has_profiles(directory):
    return os.path.isfile(os.path.join(directory, "profiles.yml"))


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if not _has_profiles(profiles_dir):
            raise ConfigError("no profiles.yml found in %s" % profiles_dir)
        return profiles_dir

    candidates = []
    env_dir = os.environ.get("DMT_PROFILES_DIR")
    if env_dir:
        candidates.append(env_dir)
    home = Path.home()
    candidates.extend([project_dir, str(home / ".dmt"), str(home / ".dbt")])

    for candidate in candidates:
        if _has_profiles(candidate):
            return candidate
    return None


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

    file_path = base / (module_name + ".py")
    search = None
    if not file_path.is_file():
        file_path = base / module_name / "__init__.py"
        search = [str(base / module_name)]
    file_path = file_path.resolve()

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == file_path:
        return existing

    spec = importlib.util.spec_from_file_location(
        module_name, str(file_path), submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError("no profiles.yml found")
    path = os.path.join(directory, "profiles.yml")

    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    data = yaml.safe_load(render_text(text, project=project, source_name=path))

    profile_name = project.profile
    if not isinstance(data, dict) or not isinstance(data.get(profile_name), dict):
        raise ConfigError("profile %s not found" % profile_name, path=path)
    profile = data[profile_name]

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    if target_name is None or not isinstance(outputs.get(target_name), dict):
        raise ConfigError(
            "target %s not found in profile %s" % (target_name, profile_name),
            path=path,
        )
    output = outputs[target_name]

    for required in ("type", "schema"):
        if required not in output:
            raise ConfigError(
                "target %s has no %s" % (target_name, required), path=path
            )

    adapter_type = output["type"]
    if adapter_type not in ADAPTER_TYPES:
        raise ConfigError(
            "unknown adapter type %s; valid types: %s"
            % (adapter_type, ", ".join(ADAPTER_TYPES)),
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

    logging_mod = None
    for key in SECRET_KEYS:
        if key not in credentials:
            continue
        value = credentials[key]
        if key == "keyfile_json" and not isinstance(value, str):
            value = json.dumps(value)
        if isinstance(value, str):
            if logging_mod is None:
                logging_mod = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
            logging_mod.register_secret(value)

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter_type,
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# --------------------------------------------------------------------------
# Folder-scoped config
# --------------------------------------------------------------------------


def folder_config(project, package, rel_dir):
    node = project.models.get(package)
    if not isinstance(node, dict):
        return {}

    levels = [node]
    for segment in rel_dir.split("/"):
        if not segment:
            continue
        child = node.get(segment)
        if not isinstance(child, dict):
            break
        node = child
        levels.append(node)

    result = {}
    for level in levels:
        for raw_key, value in level.items():
            if not isinstance(raw_key, str) or not raw_key.startswith("+"):
                continue
            key = raw_key[1:]
            if key not in FOLDER_CONFIG_KEYS:
                raise ConfigError("unknown config key %s" % raw_key)
            if key == "tags":
                tags = result.setdefault("tags", [])
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
            elif key == "meta":
                meta = dict(result.get("meta", {}))
                meta.update(value)
                result["meta"] = meta
            else:
                result[key] = value
    return result
