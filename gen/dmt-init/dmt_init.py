"""dmt init: scaffold a new dmt project directory."""

import os
import re
import sys

USAGE = "usage: dmt init NAME [--adapter TYPE] [--dir DIR]"

ADAPTER_KEYS = {
    "postgres": ["host", "port", "user", "password", "dbname", "sslmode"],
    "redshift": ["host", "port", "user", "password", "dbname"],
    "snowflake": ["account", "user", "password", "role", "warehouse", "database"],
    "bigquery": ["project", "location", "method", "keyfile"],
    "databricks": ["host", "http_path", "token", "catalog"],
    "sqlserver": ["server", "port", "database", "user", "password", "driver"],
    "synapse": ["server", "port", "database", "user", "password", "driver"],
    "fabric": ["server", "port", "database", "user", "password", "driver"],
    "oracle": ["user", "password", "dsn"],
    "duckdb": [],
}

SECRET_KEYS = ("password", "token", "client_secret", "private_key_passphrase")

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

EXAMPLE_YML = """version: 1
entities:
  - name: customer
    description: A customer who places orders.
    columns:
      - name: id
        type: bigint
        primary_key: true
      - name: email
        type: string(320)
        nullable: false
        unique: true
      - name: created_at
        type: timestamp_tz
        default: current_timestamp
  - name: orders
    description: An order placed by a customer.
    columns:
      - name: id
        type: bigint
        primary_key: true
      - name: customer_id
        type: bigint
        nullable: false
        references: "ref('customer')"
      - name: amount
        type: decimal(12,2)
    checks:
      - expression: "amount >= 0"
"""

GITIGNORE = "target/\ndmt_packages/\n*.duckdb\n*.duckdb.wal\n"


def _project_yml(name):
    return (
        "name: %s\n"
        'version: "0.1.0"\n'
        "config-version: 1\n"
        "profile: %s\n"
        'model-paths: ["models"]\n'
    ) % (name, name)


def _profiles_yml(name, adapter):
    lines = [
        "%s:" % name,
        "  target: dev",
        "  outputs:",
        "    dev:",
    ]
    if adapter == "duckdb":
        lines.append("      type: duckdb")
        lines.append("      path: %s.duckdb" % name)
        lines.append("      schema: main")
    else:
        lines.append("      type: %s" % adapter)
        lines.append("      schema: %s" % name)
        for key in ADAPTER_KEYS[adapter]:
            if key in SECRET_KEYS:
                value = "\"{{ env_var('DMT_%s') }}\"" % key.upper()
            else:
                value = "<%s>" % key
            lines.append("      # %s: %s" % (key, value))
    return "\n".join(lines) + "\n"


def _readme(name):
    commands = [
        "dmt debug",
        "dmt compile",
        "dmt plan",
        "dmt apply",
        "dmt test",
        "dmt docs generate",
    ]
    body = ["# %s" % name, "", "A dmt project.", "", "## Commands", "", "```"]
    body.extend(commands)
    body.append("```")
    return "\n".join(body) + "\n"


def _files(name, adapter):
    return {
        ".gitignore": GITIGNORE,
        "README.md": _readme(name),
        "dmt_project.yml": _project_yml(name),
        "models/example.yml": EXAMPLE_YML,
        "profiles.yml": _profiles_yml(name, adapter),
    }


def scaffold(name, directory, adapter="duckdb"):
    os.makedirs(directory, exist_ok=True)
    created = []
    for rel, content in sorted(_files(name, adapter).items()):
        path = os.path.join(directory, *rel.split("/"))
        if os.path.exists(path):
            continue
        parent = os.path.dirname(path)
        os.makedirs(parent, exist_ok=True)
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        created.append(rel)
    return sorted(created)


def _usage_error():
    print(USAGE, file=sys.stderr)
    return 3


def main(argv, *, repo_root=None):
    args = list(argv[1:])
    name = None
    values = {"--adapter": "duckdb", "--dir": None}
    i = 0
    while i < len(args):
        token = args[i]
        if token.startswith("-"):
            if "=" in token:
                flag, value = token.split("=", 1)
            else:
                flag, value = token, None
            if flag not in values:
                return _usage_error()
            if value is None:
                if i + 1 >= len(args) or args[i + 1].startswith("-"):
                    return _usage_error()
                value = args[i + 1]
                i += 1
            if value == "":
                return _usage_error()
            values[flag] = value
        else:
            if name is not None:
                return _usage_error()
            name = token
        i += 1

    if name is None or not NAME_RE.match(name):
        return _usage_error()
    adapter = values["--adapter"]
    if adapter not in ADAPTER_KEYS:
        return _usage_error()
    directory = values["--dir"]
    if directory is None:
        directory = os.path.join(".", name)

    created = scaffold(name, directory, adapter)
    for rel in sorted(_files(name, adapter)):
        if rel in created:
            print("Created %s" % rel)
        else:
            print("Skipped %s (exists)" % rel)
    print("")
    print("Next steps:")
    print("  cd %s" % directory)
    print("  dmt debug")
    print("  dmt plan")
    return 0
