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


ADAPTER_TYPES = [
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
]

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
        return f"{self.path}: {self.message}"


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
# Dependency loading
# --------------------------------------------------------------------------


def _tool_root():
    here = Path(os.path.abspath(__file__)).parent
    for parent in [here, *here.parents]:
        if parent.name == "gen":
            return str(parent.parent)
    return str(here)


def _load_dependency(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        file_path = flat
        search = None
    else:
        file_path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(file_path)]
    file_path = os.path.realpath(file_path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Jinja rendering
# --------------------------------------------------------------------------


def _target_context(target):
    ctx = {}
    for key, value in target.credentials.items():
        if key not in SECRET_KEYS:
            ctx[key] = value
    ctx["name"] = target.target_name
    ctx["type"] = target.type
    ctx["schema"] = target.schema
    ctx["database"] = target.database
    ctx["threads"] = target.threads
    ctx["profile_name"] = target.profile_name
    return ctx


def render_text(text, *, project=None, target=None, source_name="<string>"):
    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is not None:
            return default
        raise ConfigError(f"environment variable {name} is not set", source_name)

    def var(name, default=None):
        if project is not None:
            if name in project.cli_vars:
                return project.cli_vars[name]
            if name in project.vars:
                return project.vars[name]
        if default is not None:
            return default
        raise ConfigError(f"undefined var {name}", source_name)

    context = {"env_var": env_var, "var": var}
    if target is not None:
        context["target"] = _target_context(target)

    env = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)
    try:
        return env.from_string(text).render(**context)
    except jinja2.TemplateError as exc:
        raise ConfigError(str(exc), source_name)


def _parse_yaml(text, path):
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc)
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            problem = f"{problem} at line {mark.line + 1}"
        raise ConfigError(problem, path)


# --------------------------------------------------------------------------
# dmt_project.yml
# --------------------------------------------------------------------------


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(f"no dmt_project.yml found in {project_dir}")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)
    data = _parse_yaml(rendered, path)

    if not isinstance(data, dict):
        raise ConfigError("top level must be a mapping", path)
    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(f"unknown key {key}", path)
    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError("name is missing or not a valid name", path)
    version = data.get("config-version")
    if type(version) is not int or version != 1:
        raise ConfigError("config-version must be 1", path)

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
    }
    defaults.update(data.get("defaults", {}))
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            "defaults.enforcement must be one of " + ", ".join(ENFORCEMENT_MODES),
            path,
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting", {}))

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
        profile=data.get("profile", name),
        model_paths=data.get("model-paths", ["models"]),
        target_path=data.get("target-path", "target"),
        packages_install_path=data.get("packages-install-path", "dmt_packages"),
        vars=data.get("vars", {}),
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=data.get("models", {}),
        lint=data.get("lint", {}),
        quoting=quoting,
        on_apply_start=data.get("on-apply-start", []),
        on_apply_end=data.get("on-apply-end", []),
    )


# --------------------------------------------------------------------------
# profiles.yml
# --------------------------------------------------------------------------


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
    candidates.extend([project_dir, str(home / ".dmt"), str(home / ".dbt")])
    for candidate in candidates:
        if _has_profiles(candidate):
            return str(candidate)
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError("no profiles.yml found")
    path = os.path.join(directory, "profiles.yml")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, project=project, source_name=path)
    data = _parse_yaml(rendered, path)

    profile_name = project.profile
    profile = data.get(profile_name) if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        raise ConfigError(f"profile {profile_name} not found", path)

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    output = outputs.get(target_name)
    if not isinstance(output, dict):
        raise ConfigError(
            f"target {target_name} not found in profile {profile_name}", path
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }

    logging_mod = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
    register_secret = getattr(logging_mod, "register_secret")
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            if key == "keyfile_json" and not isinstance(value, str):
                value = json.dumps(value)
            register_secret(str(value))

    for required in ("type", "schema"):
        if required not in output:
            raise ConfigError(
                f"target {target_name} is missing required key {required}", path
            )
    adapter = output["type"]
    if adapter not in ADAPTER_TYPES:
        raise ConfigError(
            f"unknown adapter type {adapter}; valid types: "
            + ", ".join(ADAPTER_TYPES),
            path,
        )

    database = None
    for key in ("database", "project", "catalog", "dbname"):
        if key in output:
            database = output[key]
            break

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter,
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# --------------------------------------------------------------------------
# Folder config
# --------------------------------------------------------------------------


def folder_config(project, package, rel_dir):
    result = {}
    segments = [package] + ([s for s in rel_dir.split("/") if s] if rel_dir else [])
    node = project.models
    for segment in segments:
        nxt = node.get(segment) if isinstance(node, dict) else None
        if not isinstance(nxt, dict):
            break
        node = nxt
        for key, value in node.items():
            if not key.startswith("+"):
                continue
            name = key[1:]
            if name not in FOLDER_CONFIG_KEYS:
                raise ConfigError(f"unknown config key {key}")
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
