"""Project config: dmt_project.yml, profiles.yml targets, Jinja rendering, folder config."""

import dataclasses
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import jinja2
import yaml


SECRET_KEYS = (
    "password",
    "private_key",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
)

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

ENFORCEMENT_MODES = ("auto", "native", "informational", "test")

PROJECT_KEYS = (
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

FOLDER_KEYS = ("schema", "tags", "subject_area", "owner", "enabled", "enforcement", "meta")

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


@dataclasses.dataclass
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


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


# ---------------------------------------------------------------------------
# Jinja rendering
# ---------------------------------------------------------------------------

def render_text(text, *, project=None, target=None, source_name="<string>"):
    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is None:
            raise ConfigError(source_name, f"environment variable {name} is not set")
        return default

    def var(name, default=None):
        if project is not None:
            if name in project.cli_vars:
                return project.cli_vars[name]
            if name in project.vars:
                return project.vars[name]
        if default is None:
            raise ConfigError(source_name, f"undefined var {name}")
        return default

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
        return env.from_string(text).render(context)
    except jinja2.TemplateError as exc:
        raise ConfigError(source_name, str(exc))


# ---------------------------------------------------------------------------
# dmt_project.yml
# ---------------------------------------------------------------------------

def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(None, f"no dmt_project.yml found in {project_dir}")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)
    try:
        data = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        raise ConfigError(path, f"invalid YAML: {exc}")
    if not isinstance(data, dict):
        raise ConfigError(path, "top level must be a mapping")

    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(path, f"name is missing or not a valid name: {name!r}")
    if data.get("config-version") != 1:
        raise ConfigError(path, "config-version must be 1")
    for key in data:
        if key not in PROJECT_KEYS:
            raise ConfigError(path, f"unknown key {key}")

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
            f"defaults.enforcement must be one of {', '.join(ENFORCEMENT_MODES)}",
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting") or {})

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
        profile=data.get("profile", name),
        model_paths=data.get("model-paths", ["models"]),
        fixture_paths=data.get("fixture-paths", ["fixtures"]),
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

def _has_profiles(directory):
    return os.path.isfile(os.path.join(directory, "profiles.yml"))


def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if _has_profiles(profiles_dir):
            return str(profiles_dir)
        raise ConfigError(profiles_dir, f"no profiles.yml found in {profiles_dir}")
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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = Path(__file__).resolve().parent
    for directory in (here, *here.parents):
        if directory.name == "gen":
            return directory.parent
    return None


def _load_dmt_logging(repo_root):
    base = None
    if repo_root is not None:
        candidate = Path(repo_root) / "gen" / "dmt-logging"
        if candidate.is_dir():
            base = candidate
    if base is None:
        base = _tool_root() / "gen" / "dmt-logging"
    file_path = base / "dmt_logging" / "__init__.py"
    if not file_path.is_file():
        file_path = base / "dmt_logging.py"
    file_path = file_path.resolve()

    existing = sys.modules.get("dmt_logging")
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == file_path:
        return existing

    spec = importlib.util.spec_from_file_location("dmt_logging", str(file_path))
    module = importlib.util.module_from_spec(spec)
    sys.modules["dmt_logging"] = module
    spec.loader.exec_module(module)
    return module


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError(None, "no profiles.yml found")
    path = os.path.join(directory, "profiles.yml")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    data = yaml.safe_load(render_text(text, project=project, source_name=path))

    profile_name = project.profile
    if not isinstance(data, dict) or not isinstance(data.get(profile_name), dict):
        raise ConfigError(path, f"profile {profile_name} not found")
    profile = data[profile_name]

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    if target_name not in outputs:
        raise ConfigError(path, f"target {target_name} not found in profile {profile_name}")
    output = outputs[target_name]

    for key in ("type", "schema"):
        if key not in output:
            raise ConfigError(
                path, f"target {target_name} of profile {profile_name} has no {key}"
            )
    adapter = output["type"]
    if adapter not in ADAPTER_TYPES:
        raise ConfigError(
            path,
            f"unknown adapter type {adapter}; valid types: {', '.join(ADAPTER_TYPES)}",
        )

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }
    database = next(
        (output[k] for k in ("database", "project", "catalog", "dbname") if k in output),
        None,
    )

    logging_mod = _load_dmt_logging(repo_root)
    register_secret = _get(logging_mod, "register_secret")
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            register_secret(value if isinstance(value, str) else json.dumps(value))

    return TargetConfig(
        profile_name=profile_name,
        target_name=target_name,
        type=adapter,
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# ---------------------------------------------------------------------------
# Folder-scoped config
# ---------------------------------------------------------------------------

def folder_config(project, package, rel_dir):
    result = {}
    segments = [s for s in rel_dir.split("/") if s]
    node = project.models.get(package)
    for segment in segments + [None]:
        if not isinstance(node, dict):
            break
        for raw_key, value in node.items():
            if not str(raw_key).startswith("+"):
                continue
            key = raw_key[1:]
            if key not in FOLDER_KEYS:
                raise ConfigError(None, f"unknown folder config key {raw_key}")
            if key == "tags":
                tags = list(result.get("tags", []))
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
                result["tags"] = tags
            elif key == "meta":
                merged = dict(result.get("meta", {}))
                merged.update(value)
                result["meta"] = merged
            else:
                result[key] = value
        node = node.get(segment) if segment is not None else None
    return result
