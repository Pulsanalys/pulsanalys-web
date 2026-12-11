"""Verify the document root before deploying the static Astro build."""
import os
import re
import stat
from pathlib import Path
from http.client import HTTPSConnection

import paramiko


def required(name):
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing {name}")
    return value


def verify(sftp, url):
    marker = "onecom-target.txt"
    with sftp.open(marker, "rb") as f:
        token = f.read(128).strip()
    if not re.fullmatch(rb"[a-f0-9]{32}", token):
        raise ValueError("Invalid target marker")
    conn = HTTPSConnection(url[8:], timeout=15)
    try:
        conn.request("GET", "/" + marker, headers={"Cache-Control": "no-cache"})
        response = conn.getresponse()
        if response.status != 200 or response.read(128).strip() != token:
            raise ValueError("HTTPS and SFTP targets do not match")
    finally:
        conn.close()


def deploy(sftp):
    url = required("SITE_URL")
    root = required("ROOT")
    if not re.fullmatch(r"https://[a-z0-9.-]+", url) or not root.startswith("/") or ".." in root.split("/"):
        raise ValueError("Use an HTTPS origin and absolute SFTP directory")
    sftp.chdir(root)
    verify(sftp, url)
    dist = Path("dist")
    files = []
    for path in dist.rglob("*"):
        rel = path.relative_to(dist)
        if path.is_symlink() or any(p.startswith(".") for p in rel.parts):
            raise ValueError(f"Unexpected path {rel}")
        if path.is_file() and str(rel) not in {"_headers", "_redirects", "_routes.json"}:
            if path.suffix.lower() in {".php", ".phtml", ".cgi"} or str(rel) == "onecom-target.txt":
                raise ValueError(f"Unexpected file {rel}")
            files.append(str(rel))
    if "index.html" not in files:
        raise ValueError("Missing homepage")
    print(f"Verified {url}, {len(files)} files")
    if required("PUBLISH") != "true":
        print("Read-only verification complete")
        return
    if required("APPROVED_URL") != url:
        raise ValueError("Target has not been approved")
    if os.getenv("PUBLIC_STAGING") == "false":
        required("PUBLIC_TURNSTILE_SITE_KEY")
    checked = set()
    for name in sorted(files, key=lambda n: (n == "index.html", n.endswith(".html"), n)):
        for parent in reversed(Path(name).parents):
            if parent == Path(".") or parent in checked:
                continue
            try:
                mode = sftp.lstat(str(parent)).st_mode
            except FileNotFoundError:
                sftp.mkdir(str(parent))
            else:
                if not stat.S_ISDIR(mode):
                    raise ValueError(f"Unsafe directory {parent}")
            checked.add(parent)
        tmp = name + ".tmp-" + required("GITHUB_RUN_ID") + "-" + required("GITHUB_RUN_ATTEMPT")
        sftp.put(str(dist / name), tmp)
        sftp.posix_rename(tmp, name)
    print("Upload complete")


if __name__ == "__main__":
    host = required("HOST")
    entry = paramiko.hostkeys.HostKeyEntry.from_line(required("KNOWN_HOST").strip())
    if not entry or host not in entry.hostnames:
        raise ValueError("Expected verified known_hosts line for SFTP_HOST")
    with paramiko.SSHClient() as client:
        client.get_host_keys().add(host, entry.key.get_name(), entry.key)
        client.connect(host, port=22, username=required("LOGIN"), password=required("PASSWORD"),
                       look_for_keys=False, allow_agent=False, timeout=20)
        with client.open_sftp() as sftp:
            sftp.get_channel().settimeout(60)
            deploy(sftp)
