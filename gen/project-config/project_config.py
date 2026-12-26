"""Project config: loads dmt_project.yml and the selected profiles.yml target,
renders Jinja with env_var / var / target, and computes folder-scoped config."""

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import jinja2
import jinja2.sandbox
import yaml


PROJECT_FILE = "dmt_project.yml"
PROFILES_FILE = "profiles.yml"

ADAPTER_TYPES = (
    "snowflake", "bigquery", "redshift", "databricks", "sqlserver",
    "synapse", "fabric", "postgres", "oracle", "duckdb",
)

SECRET_KEYS = (
    "password", "private_key", "private_key_passphrase", "token",
    "client_secret", "keyfile_json",
)

PROJECT_KEYS = (
    "name", "version", "config-version", "profile", "model-paths",
    "fixture-paths", "target-path", "packages-install-path", "vars",
    "defaults", "models", "lint", "quoting", "on-apply-start",
    "on-apply-end", "postgres",
)

ENFORCEMENT_MODES = ("auto", "native", "informational", "test")
CONSTRAINT_VALIDATION_MODES = ("immediate", "deferred")

FOLDER_CONFIG_KEYS = (
    "schema", "tags", "subject_area", "owner", "enabled", "enforcement", "meta",
)

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class ConfigError(Exception):
    def __init__(self, path, message):
        self.path = path
        self.message = message
        super().__init__(self.__str__())

    def __str__(self):
        if self.path is None:
            return self.message
        return f"{self.path}: {self.message}"


def _default_defaults():
    return {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }


@dataclass
class ProjectConfig:
    name: str
    version: str = "0.1.0"
    project_dir: str = "."
    profile: str = None
    model_paths: list = field(default_factory=lambda: ["models"])
    fixture_paths: list = field(default_factory=lambda: ["fixtures"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = field(default_factory=dict)
    cli_vars: dict = field(default_factory=dict)
    defaults: dict = field(default_factory=_default_defaults)
    models: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    quoting: dict = field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = field(default_factory=list)
    on_apply_end: list = field(default_factory=list)
    postgres: dict = field(default_factory=lambda: {"extensions": []})


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: str = None
    threads: int = 4
    credentials: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if d.name == "gen":
            return str(d.parent)
    return None


def _load_dependency(repo_root, slug, module_name):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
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
    cli_vars = project.cli_vars if project is not None else {}
    project_vars = project.vars if project is not None else {}

    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is None:
            raise ConfigError(source_name, f"environment variable {name} is not set")
        return default

    def var(name, default=None):
        if name in cli_vars:
            return cli_vars[name]
        if name in project_vars:
            return project_vars[name]
        if default is None:
            raise ConfigError(source_name, f"undefined var {name}")
        return default

    context = {"env_var": env_var, "var": var}
    if target is not None:
        context["target"] = _target_context(target)

    env = jinja2.sandbox.ImmutableSandboxedEnvironment(
        undefined=jinja2.StrictUndefined, autoescape=False
    )
    env.globals.clear()
    try:
        return env.from_string(text).render(context)
    except jinja2.TemplateError as e:
        raise ConfigError(source_name, str(e)) from None


# ---------------------------------------------------------------------------
# dmt_project.yml


def _normalize_postgres(path, value):
    if value is None:
        return {"extensions": []}
    if not isinstance(value, dict):
        raise ConfigError(path, f"dmt_project.yml: postgres must be a mapping, got {value!r}")
    for key in value:
        if key != "extensions":
            raise ConfigError(path, f"dmt_project.yml: unknown postgres key {key!r}")
    extensions = value.get("extensions")
    if extensions is None:
        return {"extensions": []}
    if not isinstance(extensions, list):
        raise ConfigError(
            path, f"dmt_project.yml: postgres.extensions must be a list, got {extensions!r}"
        )
    result = []
    seen = set()
    for entry in extensions:
        if isinstance(entry, str) and entry:
            normalized = {"name": entry, "schema": None}
        elif (
            isinstance(entry, dict)
            and isinstance(entry.get("name"), str)
            and entry["name"]
            and set(entry) <= {"name", "schema"}
            and ("schema" not in entry or isinstance(entry["schema"], str))
        ):
            normalized = {"name": entry["name"], "schema": entry.get("schema")}
        else:
            raise ConfigError(
                path, f"dmt_project.yml: invalid postgres.extensions entry {entry!r}"
            )
        lowered = normalized["name"].lower()
        if lowered in seen:
            raise ConfigError(
                path,
                f"dmt_project.yml: duplicate postgres.extensions entry {normalized['name']!r}",
            )
        seen.add(lowered)
        result.append(normalized)
    return {"extensions": result}


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, PROJECT_FILE)
    if not os.path.isfile(path):
        raise ConfigError(None, f"no dmt_project.yml found in {project_dir}")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rendered = render_text(text, source_name=path)
    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as e:
        raise ConfigError(path, f"invalid YAML: {e}") from None
    if not isinstance(data, dict):
        raise ConfigError(path, "top level must be a mapping")

    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ConfigError(path, f"name is missing or not a valid name: {name!r}")
    config_version = data.get("config-version")
    if type(config_version) is not int or config_version != 1:
        raise ConfigError(path, f"config-version must be 1, got {config_version!r}")
    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(path, f"unknown top-level key {key!r}")

    def opt(key, default):
        value = data.get(key)
        return default if value is None else value

    defaults = {**_default_defaults(), **opt("defaults", {})}
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            path,
            f"defaults.enforcement must be one of {', '.join(ENFORCEMENT_MODES)}, "
            f"got {defaults['enforcement']!r}",
        )
    if defaults["constraint_validation"] not in CONSTRAINT_VALIDATION_MODES:
        raise ConfigError(
            path,
            "defaults.constraint_validation must be one of "
            f"{', '.join(CONSTRAINT_VALIDATION_MODES)}, "
            f"got {defaults['constraint_validation']!r}",
        )

    return ProjectConfig(
        name=name,
        version=opt("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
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
        quoting={"identifier": False, **opt("quoting", {})},
        on_apply_start=opt("on-apply-start", []),
        on_apply_end=opt("on-apply-end", []),
        postgres=_normalize_postgres(path, data.get("postgres")),
    )


# ---------------------------------------------------------------------------
# profiles.yml


def _has_profiles(directory):
    return os.path.isfile(os.path.join(str(directory), PROFILES_FILE))


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if _has_profiles(profiles_dir):
            return profiles_dir
        raise ConfigError(None, f"no profiles.yml found in {profiles_dir}")
    env_dir = os.environ.get("DMT_PROFILES_DIR")
    if env_dir and _has_profiles(env_dir):
        return env_dir
    home = Path.home()
    for candidate in (project_dir, str(home / ".dmt"), str(home / ".dbt")):
        if _has_profiles(candidate):
            return candidate
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError(
            None,
            "no profiles.yml found (searched --profiles-dir, DMT_PROFILES_DIR, "
            "the project directory, ~/.dmt, ~/.dbt)",
        )
    path = os.path.join(directory, PROFILES_FILE)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    data = yaml.safe_load(render_text(text, project=project, source_name=path))

    profile_name = project.profile
    profile = data.get(profile_name) if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        raise ConfigError(path, f"profile {profile_name} not found")

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    output = outputs.get(target_name)
    if not isinstance(output, dict):
        raise ConfigError(
            path, f"target {target_name} not found in profile {profile_name}"
        )
    for key in ("type", "schema"):
        if key not in output:
            raise ConfigError(
                path, f"target {target_name} of profile {profile_name} has no {key}"
            )
    adapter_type = output["type"]
    if adapter_type not in ADAPTER_TYPES:
        raise ConfigError(
            path,
            f"unknown adapter type {adapter_type!r}; valid types: "
            f"{', '.join(ADAPTER_TYPES)}",
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }
    database = next(
        (output[k] for k in ("database", "project", "catalog", "dbname")
         if output.get(k) is not None),
        None,
    )

    logging_mod = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
    register_secret = getattr(logging_mod, "register_secret")
    for key, value in credentials.items():
        if key in SECRET_KEYS:
            register_secret(
                json.dumps(value)
                if key == "keyfile_json" and not isinstance(value, str)
                else str(value)
            )

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter_type,
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# ---------------------------------------------------------------------------
# Folder config


def folder_config(project, package, rel_dir):
    result = {}
    node = project.models
    for segment in [package] + rel_dir.split("/"):
        child = node.get(segment)
        if not isinstance(child, dict):
            break
        node = child
        for key, value in node.items():
            if not isinstance(key, str) or not key.startswith("+"):
                continue
            name = key[1:]
            if name not in FOLDER_CONFIG_KEYS:
                raise ConfigError(
                    os.path.join(project.project_dir, PROJECT_FILE),
                    f"unknown folder config key {key}",
                )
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
