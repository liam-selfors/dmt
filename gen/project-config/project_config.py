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

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(Exception):
    def __init__(self, path, message):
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
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: str = None
    threads: int = 4
    credentials: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Jinja rendering
# ---------------------------------------------------------------------------


def render_text(text, *, project=None, target=None, source_name="<string>"):
    project_vars = project.vars if project is not None else {}
    cli_vars = project.cli_vars if project is not None else {}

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
        target_ctx = {
            k: v for k, v in target.credentials.items() if k not in SECRET_KEYS
        }
        target_ctx.update(
            {
                "name": target.target_name,
                "type": target.type,
                "schema": target.schema,
                "database": target.database,
                "threads": target.threads,
                "profile_name": target.profile_name,
            }
        )
        context["target"] = target_ctx

    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    try:
        return env.from_string(text).render(**context)
    except jinja2.TemplateError as e:
        raise ConfigError(source_name, str(e))


# ---------------------------------------------------------------------------
# dmt_project.yml
# ---------------------------------------------------------------------------


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(None, f"no dmt_project.yml found in {project_dir}")
    with open(path, encoding="utf-8") as f:
        text = f.read()

    rendered = render_text(text, source_name=path)
    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as e:
        raise ConfigError(path, f"invalid YAML: {e}")

    if not isinstance(data, dict):
        raise ConfigError(path, "top level must be a mapping")

    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(path, f"unknown key {key}")

    if "name" not in data:
        raise ConfigError(path, "missing required key name")
    name = data["name"]
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(path, f"invalid name {name!r}")

    if data.get("config-version") != 1:
        raise ConfigError(path, "config-version must be 1")

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
    }
    defaults.update(data.get("defaults") or {})
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            path,
            f"invalid defaults.enforcement {defaults['enforcement']!r}; "
            f"expected one of {', '.join(ENFORCEMENT_MODES)}",
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting") or {})

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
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


# ---------------------------------------------------------------------------
# profiles.yml
# ---------------------------------------------------------------------------


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if os.path.isfile(os.path.join(profiles_dir, "profiles.yml")):
            return profiles_dir
        raise ConfigError(None, f"no profiles.yml found in {profiles_dir}")

    home = Path.home()
    candidates = [
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        str(home / ".dmt"),
        str(home / ".dbt"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return candidate
    return None


def _tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dependency(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    dep_dir = os.path.join(repo_root, rel) if repo_root is not None else None
    if dep_dir is None or not os.path.isdir(dep_dir):
        tool_root = _tool_root()
        if tool_root is not None:
            dep_dir = os.path.join(str(tool_root), rel)

    flat = os.path.join(dep_dir, module_name + ".py")
    if os.path.isfile(flat):
        file_path = flat
        search = None
    else:
        file_path = os.path.join(dep_dir, module_name, "__init__.py")
        search = [os.path.dirname(file_path)]

    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
        return existing

    spec = importlib.util.spec_from_file_location(
        module_name, file_path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    found = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if found is None:
        raise ConfigError(None, "no profiles.yml found")
    path = os.path.join(found, "profiles.yml")
    with open(path, encoding="utf-8") as f:
        text = f.read()

    data = yaml.safe_load(render_text(text, project=project, source_name=path))

    profile_name = project.profile
    if not isinstance(data, dict) or profile_name not in data:
        raise ConfigError(path, f"profile {profile_name} not found")
    profile = data[profile_name]

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    if target_name is None or target_name not in outputs:
        raise ConfigError(
            path, f"target {target_name} not found in profile {profile_name}"
        )
    output = outputs[target_name]

    for key in ("type", "schema"):
        if key not in output:
            raise ConfigError(
                path, f"target {target_name} is missing required key {key}"
            )

    if output["type"] not in ADAPTER_TYPES:
        raise ConfigError(
            path,
            f"invalid adapter type {output['type']!r}; "
            f"valid types: {', '.join(ADAPTER_TYPES)}",
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }
    database = next(
        (output[k] for k in ("database", "project", "catalog", "dbname") if k in output),
        None,
    )

    logging_mod = None
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            if not isinstance(value, str):
                value = json.dumps(value) if key == "keyfile_json" else str(value)
            if logging_mod is None:
                logging_mod = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
            logging_mod.register_secret(value)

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
# Folder config
# ---------------------------------------------------------------------------


def folder_config(project, package, rel_dir):
    segments = [s for s in rel_dir.split("/") if s]
    result = {}
    node = project.models.get(package)
    index = 0
    while isinstance(node, dict):
        for key, value in node.items():
            if not key.startswith("+"):
                continue
            name = key[1:]
            if name not in FOLDER_CONFIG_KEYS:
                raise ConfigError(
                    os.path.join(project.project_dir, "dmt_project.yml"),
                    f"unknown config key {key}",
                )
            if name == "tags":
                tags = list(result.get("tags", []))
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
                result["tags"] = tags
            elif name == "meta":
                merged = dict(result.get("meta", {}))
                merged.update(value)
                result["meta"] = merged
            else:
                result[name] = value
        if index == len(segments):
            break
        node = node.get(segments[index])
        index += 1
    return result
