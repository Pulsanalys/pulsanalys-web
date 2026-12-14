"""Verify the document root before deploying the static Astro build."""
import os
import re
import stat
from pathlib import Path
from http.client import HTTPSConnection

import shlex
import secrets
import hashlib

URL = "https://pulsanalys.se"
ROOT = "/customers/f/3/1/cohcslez0/webroots/www"
PRIVATE = "/home/cohcslez0_ssh/.pulsanalys"
PUBLIC = "pa-releases"
RULES = ".htaccess"
ID = r"[0-9]+-[0-9]+"


def required(name):
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing {name}")
    return value



def get(path):
    conn = HTTPSConnection(URL[8:], timeout=15)
    try:
        conn.request("GET", path + "?check=" + secrets.token_hex(8),
                     headers={"Cache-Control": "no-cache"})
        r = conn.getresponse()
        return r.status, r.getheader("Allow"), r.read(8 * 1024 * 1024)
    finally:
        conn.close()


def read(s, path):
    with s.open(path, "rb") as f:
        return f.read()


def exists(s, path, directory=False):
    try:
        mode = s.lstat(path).st_mode
    except FileNotFoundError:
        return False
    if not (stat.S_ISDIR if directory else stat.S_ISREG)(mode):
        raise ValueError(f"Unexpected file type: {path}")
    return True


def mkdir(s, path, mode=0o755):
    if not exists(s, path, True):
        s.mkdir(path, mode)
        s.chmod(path, mode)


def write(s, path, data, mode=0o600):
    with s.open(path, "wx") as f:
        f.write(data)
    s.chmod(path, mode)


def switch(s, data):
    if data is None:
        if exists(s, RULES):
            s.remove(RULES)
        return
    temp = ".htaccess-" + secrets.token_hex(12)
    write(s, temp, data, 0o644)
    s.posix_rename(temp, RULES)


def rules(version):
    base = PUBLIC + "/" + version
    return f"""# PulsAnalys {version}
DirectoryIndex index.html
ErrorDocument 404 /404.html
RewriteEngine On
RewriteRule ^(onecom-target[.]txt|google96a48ca104615c05[.]html)$ - [END]
RewriteRule ^pa-releases/ - [F]
RewriteRule ^(.*[/])?$ {base}/$1index.html [END]
RewriteRule ^(.+)$ {base}/$1 [END]
""".encode()


def health(s, version):
    if version == "wordpress":
        status, _, page = get("/")
        if status != 200 or b"pulsanalys" not in page.lower():
            raise RuntimeError("WordPress homepage check failed")
        return
    for path in ("/", "/en/", "/utbildningar-och-forelasningar/", "/data/events.json"):
        status, _, body = get(path)
        filename = path + ("index.html" if path.endswith("/") else "")
        if status != 200 or not body or body != read(s, PUBLIC + "/" + version + filename):
            raise RuntimeError("Unexpected content at " + path)
    if get("/api/bokning")[:2] != (405, "POST"):
        raise RuntimeError("Booking route unavailable")


def backup(client, version):
    # No database credentials in process arguments, logs or public directories.
    cmd = f"""
set -eu
umask 077
cd {shlex.quote(ROOT)}
test -f wp-config.php
test -f wp-admin/index.php
test -f index.php
dest={shlex.quote(PRIVATE)}/backup-{version}
mkdir "$dest"
tar --exclude=./pa-releases -czf "$dest/wordpress.tar.gz" .
tar -tzf "$dest/wordpress.tar.gz" > /dev/null
if command -v wp >/dev/null 2>&1; then
    wp --skip-plugins --skip-themes db export "$dest/mysql.sql" --single-transaction --quick
else
    test -f "$HOME/.pulsanalys.cnf"
    mysqldump --defaults-file="$HOME/.pulsanalys.cnf" --single-transaction --quick --no-tablespaces -- {shlex.quote(os.getenv('DB_NAME') or '')} > "$dest/mysql.sql"
fi
grep -q 'CREATE TABLE .*options' "$dest/mysql.sql"
grep -q 'CREATE TABLE .*posts' "$dest/mysql.sql"
gzip "$dest/mysql.sql"
gzip -t "$dest/mysql.sql.gz"
touch "$dest/complete"
"""
    _, out, _ = client.exec_command("(" + cmd + ") >/dev/null 2>&1", timeout=1800)
    if out.channel.recv_exit_status() != 0:
        raise RuntimeError("Private backup failed. Check disk, tar, gzip and WP-CLI or MySQL settings.")


def upload(s, version):
    dist = Path("dist")
    for name in ("index.html", "en/index.html", "404.html", "data/events.json",
                 "utbildningar-och-forelasningar/index.html"):
        if not (dist / name).is_file():
            raise ValueError("Missing " + name)
    mkdir(s, PUBLIC)
    target = PUBLIC + "/" + version
    s.mkdir(target)
    s.chmod(target, 0o755)
    for path in sorted(dist.rglob("*")):
        name = path.relative_to(dist).as_posix()
        if path.is_symlink() or path.name.startswith("."):
            raise ValueError("Unexpected path " + name)
        dest = target + "/" + name
        if path.is_dir():
            mkdir(s, dest)
        elif name not in ("_headers", "_redirects", "_routes.json"):
            if re.search(r"[.](php\d*|phtml|phar|cgi|pl|shtml|py)([.]|$)", name, re.I):
                raise ValueError("Executable file " + name)
            s.put(str(path), dest)
            s.chmod(dest, 0o644)


def prune(s, active):
    # Delete only version directories recorded as successful by this tool.
    ids = sorted((n[3:] for n in s.listdir(PRIVATE)
                  if re.fullmatch("ok-" + ID, n)), key=lambda v: tuple(map(int, v.split("-"))),
                 reverse=True)
    baseline = read(s, PRIVATE + "/baseline").decode()
    for v in ids[5:]:
        if v == active:
            continue
        def remove_tree(path):
            for entry in s.listdir_attr(path):
                if "/" in entry.filename or entry.filename in (".", ".."):
                    raise ValueError("Invalid path")
                child = path + "/" + entry.filename
                if stat.S_ISDIR(entry.st_mode):
                    remove_tree(child)
                elif stat.S_ISREG(entry.st_mode):
                    s.remove(child)
                else:
                    raise ValueError("Unexpected file type")
            s.rmdir(path)
        for directory in (PUBLIC + "/" + v, PRIVATE + "/backup-" + v):
            if v == baseline and directory.startswith(PRIVATE + "/"):
                continue
            if exists(s, directory, True):
                remove_tree(directory)
        s.remove(PRIVATE + "/ok-" + v)


def deploy(s, client):
    if (os.getenv("ROOT") or ROOT) != ROOT or required("SITE_URL") != URL:
        raise ValueError("Unexpected destination")
    s.chdir(ROOT)
    if s.normalize(".") != ROOT:
        raise ValueError("Unexpected SFTP root")
    marker = read(s, "onecom-target.txt").strip()
    if not re.fullmatch(rb"[a-f0-9]{32}", marker):
        raise ValueError("Invalid target marker")
    digest = hashlib.sha256(marker).digest()
    action = required("ACTION")
    if action != "rollback":
        status, _, token = get("/onecom-target.txt")
        if status != 200 or token.strip() != marker:
            raise ValueError("Domain mismatch")
    if action == "verify":
        print("Read-only verification passed")
        return
    if action not in ("publish", "rollback", "backup") or required("APPROVED_URL") != URL:
        raise ValueError("Unapproved action")
    previous = read(s, RULES) if exists(s, RULES) else None
    original = PRIVATE + "/original"
    if action == "publish":
        required("PUBLIC_TURNSTILE_SITE_KEY")
        if required("PUBLIC_STAGING") != "false" or get("/api/bokning")[:2] != (405, "POST"):
            raise RuntimeError("Production indexing or booking route not ready")
    if action in ("publish", "backup"):
        version = required("GITHUB_RUN_ID") + "-" + required("GITHUB_RUN_ATTEMPT")
        if not re.fullmatch(ID, version):
            raise ValueError("Invalid release ID")
        mkdir(s, PRIVATE, 0o700)
        if not exists(s, original):
            if exists(s, PUBLIC, True):
                raise ValueError("Release directory already exists without original configuration")
            backup(client, version)
            write(s, PRIVATE + "/baseline", version.encode())
            write(s, original, digest + (b"0" if previous is None else b"1" + previous))
        else:
            backup(client, version)
    else:
        version = required("TARGET")
        if not exists(s, PRIVATE, True):
            raise ValueError("Missing backup directory. Run Backup one.com first if WordPress is still active.")
        if not exists(s, original):
            raise ValueError("Missing WordPress routing snapshot. Check the last backup job.")
    saved = read(s, original)
    if saved[:32] != digest or saved[32:33] not in (b"0", b"1"):
        raise ValueError("Backup does not match domain")
    baseline = saved[33:] if saved[32:33] == b"1" else None
    if previous != baseline:
        match = re.match(rb"# PulsAnalys ([0-9]+-[0-9]+)\n", previous or b"")
        if not match or previous != rules(match[1].decode()):
            raise ValueError("Unmanaged .htaccess changes; inspect before switching")
    if action == "backup":
        if (read(s, RULES) if exists(s, RULES) else None) != previous:
            raise RuntimeError("Routing changed during backup")
        print("Private WordPress archive and SQL export complete:", version)
        return
    if action == "publish":
        upload(s, version)
    elif version != "wordpress":
        if not re.fullmatch(ID, version) or not exists(s, PRIVATE + "/ok-" + version):
            raise ValueError("Choose wordpress or a retained release ID")
    if (read(s, RULES) if exists(s, RULES) else None) != previous:
        raise RuntimeError("Configuration changed during preparation")
    target = baseline if version == "wordpress" else rules(version)
    if action == "rollback" and target == previous:
        health(s, version)
        print("Already active. No routing changes:", version)
        return
    switch(s, target)
    try:
        health(s, version)
        if action == "publish":
            write(s, PRIVATE + "/ok-" + version, b"ok")
    except Exception:
        if version != "wordpress":
            switch(s, previous)
            print("Previous routing restored after failed verification")
        raise
    print("Active version:", version)
    if action == "publish":
        prune(s, version)


if __name__ == "__main__":
    import paramiko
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
            deploy(sftp, client)

