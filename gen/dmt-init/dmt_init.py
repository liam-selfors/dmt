"""dmt init: scaffold a new dmt project directory (standard library only)."""

import os
import re
import sys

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

_TSQL_KEYS = ("server", "port", "database", "user", "password", "driver")

ADAPTER_KEYS = {
    "postgres": ("host", "port", "user", "password", "dbname", "sslmode"),
    "redshift": ("host", "port", "user", "password", "dbname"),
    "snowflake": ("account", "user", "password", "role", "warehouse", "database"),
    "bigquery": ("project", "location", "method", "keyfile"),
    "databricks": ("host", "http_path", "token", "catalog"),
    "sqlserver": _TSQL_KEYS,
    "synapse": _TSQL_KEYS,
    "fabric": _TSQL_KEYS,
    "oracle": ("user", "password", "dsn"),
}

SECRET_KEYS = ("password", "token", "client_secret", "private_key_passphrase")

USAGE = "usage: dmt init NAME [--adapter TYPE] [--dir DIR]"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_EXAMPLE_MODEL = """version: 1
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
        references: ref('customer')
      - name: amount
        type: decimal(12,2)
        check: "amount >= 0"
"""

_GITIGNORE = """target/
dmt_packages/
*.duckdb
*.duckdb.wal
"""


def _project_file(name):
    return (
        "name: %s\n"
        'version: "0.1.0"\n'
        "config-version: 1\n"
        "profile: %s\n"
        'model-paths: ["models"]\n' % (name, name)
    )


def _profiles_file(name, adapter):
    lines = [
        "%s:" % name,
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: %s" % adapter,
    ]
    if adapter == "duckdb":
        lines.append("      path: %s.duckdb" % name)
        lines.append("      schema: main")
    else:
        lines.append("      schema: %s" % name)
        for key in ADAPTER_KEYS[adapter]:
            if key in SECRET_KEYS:
                value = "\"{{ env_var('DMT_%s') }}\"" % key.upper()
            else:
                value = "<%s>" % key
            lines.append("      # %s: %s" % (key, value))
    return "\n".join(lines) + "\n"


def _readme_file(name):
    return (
        "# %s\n"
        "\n"
        "A dmt project.\n"
        "\n"
        "```\n"
        "dmt debug\n"
        "dmt compile\n"
        "dmt plan\n"
        "dmt apply\n"
        "dmt test\n"
        "dmt docs generate\n"
        "```\n" % name
    )


def _files(name, adapter):
    return {
        "dmt_project.yml": _project_file(name),
        "models/example.yml": _EXAMPLE_MODEL,
        "profiles.yml": _profiles_file(name, adapter),
        ".gitignore": _GITIGNORE,
        "README.md": _readme_file(name),
    }


def scaffold(name, directory, adapter="duckdb"):
    created = []
    for rel, content in sorted(_files(name, adapter).items()):
        path = os.path.join(directory, *rel.split("/"))
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        created.append(rel)
    return sorted(created)


def _usage_error():
    print(USAGE, file=sys.stderr)
    return 3


def main(argv, *, repo_root=None):
    args = list(argv)
    if len(args) < 2:
        return _usage_error()
    name = args[1]
    if not _NAME_RE.match(name):
        return _usage_error()
    values = {"--adapter": "duckdb", "--dir": None}
    rest = args[2:]
    i = 0
    while i < len(rest):
        arg = rest[i]
        if "=" in arg:
            flag, value = arg.split("=", 1)
        else:
            flag, value = arg, None
            if flag in values:
                i += 1
                if i >= len(rest):
                    return _usage_error()
                value = rest[i]
        if flag not in values:
            return _usage_error()
        if not value:
            return _usage_error()
        values[flag] = value
        i += 1
    adapter = values["--adapter"]
    if adapter not in ADAPTER_TYPES:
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
