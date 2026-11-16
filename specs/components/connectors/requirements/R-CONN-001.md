# R-CONN-001

**R-CONN-001** — `connect` MUST import the driver module of `interface/data/ConnectionKeys.md` for `target.type` and open a connection from the target's credentials and `database` as that table states. A missing required key MUST raise `ConnectionFailed` naming the key; a driver that cannot be imported MUST raise `ConnectionFailed` with the message `install <pip package> to use the <type> adapter`.
