"""Run a read-only PHP CLI probe without uploading files or logging server output."""
import json
import os
from pathlib import Path
import re
import shlex

from onecom import deploy, required, session

ERRORS = {
    10: "Invalid configuration",
    11: "PHP CLI needs PDO MySQL",
    12: "Connection failed. Check ONECOM_DB_HOST, DB name and credentials",
    13: "Could not start read-only transaction",
    14: "Both booking tables must be visible and use InnoDB",
    15: "Check events columns and SELECT access",
    16: "Check events_registrations columns and SELECT access",
    17: "Could not verify an existing registration linked to an event",
}


def check():
    if required("ACTION") != "verify":
        raise ValueError("Only verification is allowed")
    config = dict(host=os.getenv("DB_HOST_OVERRIDE") or "localhost", name=required("DB_NAME"),
                  user=required("DB_USER"), password=required("DB_PASSWORD"))
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", config["host"]) or not re.fullmatch(r"[a-zA-Z0-9_]+", config["name"]):
        raise ValueError("Invalid database host or name")
    deploy()  # Existing read-only HTTPS and SFTP domain marker verification.
    program = Path(__file__).with_suffix(".php").read_text().removeprefix("<?php").strip()
    with session() as (_, client):
        stdin, stdout, _ = client.exec_command(
            "php -d display_errors=0 -d log_errors=0 -r " + shlex.quote(program), timeout=30)
        stdin.write(json.dumps(config).encode())
        stdin.flush()
        stdin.channel.shutdown_write()
        status = stdout.channel.recv_exit_status()
        if status:
            raise RuntimeError(ERRORS.get(status, "PHP CLI probe failed"))
    print("MariaDB read check passed: both InnoDB tables, required columns and linked registration.")


if __name__ == "__main__":
    check()
