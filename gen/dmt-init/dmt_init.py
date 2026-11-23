"""dmt init: scaffold a new dmt project directory."""

import os
import re
import sys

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

USAGE = "usage: dmt init NAME [--adapter TYPE] [--dir DIR]"


def _project_yml(name):
    return (
        "name: %s\n"
        'version: "0.1.0"\n'
        "config-version: 1\n"
        "profile: %s\n"
        'model-paths: ["models"]\n'
    ) % (name, name)


EXAMPLE_YML = """version: 1
entities:
  - name: customer
    description: A customer who places orders.
    columns:
      - name: id
        type: bigint
        primary_key: true
        description: Surrogate key of the customer.
      - name: email
        type: string(320)
        nullable: false
        unique: true
        description: Email address of the customer.
      - name: created_at
        type: timestamp_tz
        default: current_timestamp
        description: When the customer was created.
  - name: orders
    description: An order placed by a customer.
    columns:
      - name: id
        type: bigint
        primary_key: true
        description: Surrogate key of the order.
      - name: customer_id
        type: bigint
        nullable: false
        references: "ref('customer')"
        description: The customer who placed the order.
      - name: amount
        type: decimal(12,2)
        checks:
          - "amount >= 0"
        description: Order amount.
"""


def _profiles_yml(name, adapter):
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


GITIGNORE = "target/\ndmt_packages/\n*.duckdb\n*.duckdb.wal\n"


def _readme(name):
    return (
        "# %s\n"
        "\n"
        "A dmt project.\n"
        "\n"
        "## Commands\n"
        "\n"
        "```\n"
        "dmt debug\n"
        "dmt compile\n"
        "dmt plan\n"
        "dmt apply\n"
        "dmt test\n"
        "dmt docs generate\n"
        "```\n"
    ) % name


def _files(name, adapter):
    return {
        "dmt_project.yml": _project_yml(name),
        "models/example.yml": EXAMPLE_YML,
        "profiles.yml": _profiles_yml(name, adapter),
        ".gitignore": GITIGNORE,
        "README.md": _readme(name),
    }


def scaffold(name, directory, adapter="duckdb"):
    os.makedirs(directory, exist_ok=True)
    created = []
    for rel, content in _files(name, adapter).items():
        path = os.path.join(directory, *rel.split("/"))
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "x", encoding="utf-8") as fh:
            fh.write(content)
        created.append(rel)
    return sorted(created)


def _usage():
    sys.stderr.write(USAGE + "\n")
    return 3


def main(argv, *, repo_root=None):
    args = list(argv[1:])
    name = None
    opts = {"--adapter": "duckdb", "--dir": None}
    i = 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("-"):
            if "=" in arg:
                flag, value = arg.split("=", 1)
            else:
                flag = arg
                if i + 1 >= len(args):
                    return _usage()
                i += 1
                value = args[i]
            if flag not in opts:
                return _usage()
            opts[flag] = value
        else:
            if name is not None:
                return _usage()
            name = arg
        i += 1
    if name is None or not NAME_RE.match(name):
        return _usage()
    adapter = opts["--adapter"]
    if adapter not in ADAPTER_KEYS:
        return _usage()
    directory = opts["--dir"]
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
