"""Verify the document root before deploying the static Astro build."""
import os
import socket
import time
from contextlib import contextmanager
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
    # Only transmit a stage exit code to the runner. Never print DB client output.
    endpoint = os.getenv("DB_HOST_OVERRIDE", "").strip()
    if endpoint and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", endpoint):
        raise ValueError("Invalid ONECOM_DB_HOST. Use a hostname without protocol or port")
    host = shlex.quote(endpoint)
    db = shlex.quote(os.getenv("DB_NAME") or "")
    cmd = f"""
set -eu
umask 077
export LC_ALL=C
cd {shlex.quote(ROOT)} || exit 31
test -f wp-config.php && test -f wp-admin/index.php && test -f index.php || exit 32
command -v tar || exit 33
command -v gzip || exit 34
command -v grep || exit 35
if command -v wp; then
    provider=wp
else
    provider=mysql
    command -v mysqldump || exit 36
    test -r "$HOME/.pulsanalys.cnf" || exit 37
    test -n {db} || exit 38
fi
dest={shlex.quote(PRIVATE)}/backup-{version}
mkdir "$dest" || exit 39
# Only discard partial output from the new directory we created.
cleanup() {{
    if ! test -f "$dest/complete"; then
        rm -f "$dest/mysql.sql" "$dest/mysql.sql.gz" "$dest/wordpress.tar.gz"
    fi
    rm -f "$dest/db.err" "$dest/tar.err"
    rmdir "$dest" 2>/dev/null || true
}}
trap cleanup EXIT
if test "$provider" = wp; then
    # WP-CLI already supplies --no-tablespaces. Bare --no-* options may be negated.
    set --
    if test -n {host}; then
        set -- --host={host} --protocol=TCP --default-character-set=utf8mb4
    fi
    if ! wp --skip-plugins --skip-themes db export "$dest/mysql.sql" --single-transaction --quick "$@" 2>"$dest/db.err"; then
        grep -qi 'access denied' "$dest/db.err" && exit 51
        grep -qi 'unknown variable' "$dest/db.err" && exit 58
        grep -Eqi 'connect to|connection refused|unknown server host' "$dest/db.err" && exit 52
        grep -Eqi 'privilege|permission denied' "$dest/db.err" && exit 53
        grep -Eqi 'not found|no such file' "$dest/db.err" && exit 54
        exit 42
    fi
else
    mysqldump --defaults-file="$HOME/.pulsanalys.cnf" --single-transaction --quick --no-tablespaces -- {db} > "$dest/mysql.sql" || exit 43
fi
grep -q 'CREATE TABLE .*options' "$dest/mysql.sql" || exit 44
grep -q 'CREATE TABLE .*posts' "$dest/mysql.sql" || exit 45
gzip "$dest/mysql.sql" || exit 46
gzip -t "$dest/mysql.sql.gz" || exit 47
for attempt in 1 2 3; do
    if tar --anchored --exclude=./pa-releases --exclude=./wp-content/cache/asset-cleanup -czf "$dest/wordpress.tar.gz" . 2>"$dest/tar.err"; then
        break
    else
        rc=$?
    fi
    grep -Eqi 'quota exceeded|no space left|file too large' "$dest/tar.err" && exit 55
    grep -qi 'permission denied' "$dest/tar.err" && exit 56
    test "$rc" = 1 || exit 40
    grep -Eq 'file changed as we read it|file removed before we read it' "$dest/tar.err" || exit 40
    test "$attempt" != 3 || exit 57
    sleep 2
done
tar -tzf "$dest/wordpress.tar.gz" || exit 41
touch "$dest/complete" || exit 48
"""
    _, out, _ = client.exec_command("(" + cmd + ") >/dev/null 2>&1", timeout=1800)
    status = out.channel.recv_exit_status()
    errors = {
        31: "SSH cannot enter the configured webroot",
        32: "Required WordPress files missing in SSH webroot",
        33: "tar missing from SSH PATH",
        34: "gzip missing from SSH PATH",
        35: "grep missing from SSH PATH",
        36: "Neither wp nor mysqldump found in non-interactive SSH PATH",
        37: "No wp command. Create readable ~/.pulsanalys.cnf (mode 600) per docs/ONECOM.md",
        38: "No wp command. Set ONECOM_DB_NAME in GitHub environment onecom",
        39: "Cannot create private backup folder. Check permissions, quota and existing run ID",
        40: "tar creation failed. Check disk quota, readability and files changing during backup",
        41: "WordPress archive verification failed",
        42: "WP-CLI db export failed. Check wp db check and mysqldump availability",
        43: "mysqldump failed. Check private client config, database grants, disk and --no-tablespaces support",
        44: "SQL dump lacks WordPress options table",
        45: "SQL dump lacks WordPress posts table",
        46: "SQL compression failed. Check disk quota",
        47: "Compressed SQL verification failed",
        48: "Cannot write private backup completion marker",
        51: "WP-CLI database access denied. Check database account and grants",
        52: "WP-CLI could not connect to MySQL. Check the one.com TCP endpoint and database grants",
        53: "WP-CLI export lacks privileges or filesystem permissions",
        54: "WP-CLI export could not find a required file or executable",
        55: "tar reached a storage or file size limit",
        56: "tar permission denied. Check file readability and destination permissions",
        58: "mysqldump rejected a WP-CLI option",
        57: "Files changed during all three attempts. Retry during a quiet period",
    }
    if status:
        reason = errors.get(status, "Unexpected SSH or shell failure")
        raise RuntimeError(f"Backup stopped ({status}): {reason}")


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


def connect_tcp(host):
    """Retry TCP timeouts only, before SSH negotiation or any remote operation."""
    for attempt in range(1, 4):
        try:
            return socket.create_connection((host, 22), timeout=20)
        except TimeoutError:
            if attempt == 3:
                raise TimeoutError("SSH port 22 timed out after 3 attempts before login") from None
            delay = 5 * attempt
            print(f"SSH TCP timeout ({attempt}/3). Retrying in {delay}s", flush=True)
            time.sleep(delay)


@contextmanager
def session():
    import paramiko
    host = required("HOST")
    entry = paramiko.hostkeys.HostKeyEntry.from_line(required("KNOWN_HOST").strip())
    if not entry or host not in entry.hostnames:
        raise ValueError("Expected verified known_hosts line for SFTP_HOST")
    with connect_tcp(host) as sock, paramiko.SSHClient() as client:
        client.get_host_keys().add(host, entry.key.get_name(), entry.key)
        client.connect(host, port=22, sock=sock, username=required("LOGIN"), password=required("PASSWORD"),
                       look_for_keys=False, allow_agent=False, timeout=20)
        client.get_transport().set_keepalive(20)
        with client.open_sftp() as sftp:
            sftp.get_channel().settimeout(60)
            yield sftp, client


def save_initial(s, path, data):
    # Publish only a fully written file, without replacing an existing snapshot.
    temp = path + ".tmp-" + secrets.token_hex(12)
    write(s, temp, data)
    s.rename(temp, path)


def deploy():
    with session() as (s, client):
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
            initial = not exists(s, original)
            if initial and exists(s, PUBLIC, True):
                raise ValueError("Release directory already exists without original configuration")
            # Do not keep an idle SFTP channel open during the SSH export.
            s.close()
            backup(client, version)
            print("Remote backup command completed:", version, flush=True)
        else:
            version = required("TARGET")
            if not exists(s, PRIVATE, True) or not exists(s, original):
                raise ValueError("Missing WordPress routing snapshot. Run Backup one.com first.")
            return finish(s, action, version, previous, digest, original)

    with session() as (fresh, _):
        fresh.chdir(ROOT)
        if fresh.normalize(".") != ROOT or read(fresh, "onecom-target.txt").strip() != marker:
            raise ValueError("Destination changed during backup")
        if (read(fresh, RULES) if exists(fresh, RULES) else None) != previous:
            raise RuntimeError("Routing changed during backup")
        directory = PRIVATE + "/backup-" + version
        if not exists(fresh, PRIVATE, True) or not exists(fresh, directory, True):
            raise RuntimeError("Backup directory missing after reconnect")
        for name in ("complete", "mysql.sql.gz", "wordpress.tar.gz"):
            path = directory + "/" + name
            if not exists(fresh, path) or (name != "complete" and not fresh.stat(path).st_size):
                raise RuntimeError("Missing or incomplete backup file: " + name)
        if initial:
            if exists(fresh, original) or exists(fresh, PUBLIC, True):
                raise RuntimeError("Release state changed during backup")
            pointer = PRIVATE + "/baseline"
            if exists(fresh, pointer):
                # Older runs may have stopped between the two metadata writes.
                fresh.rename(pointer, pointer + ".orphan-" + secrets.token_hex(12))
            save_initial(fresh, pointer, version.encode())
            save_initial(fresh, original, digest + (b"0" if previous is None else b"1" + previous))
        return finish(fresh, action, version, previous, digest, original)


def finish(s, action, version, previous, digest, original):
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
    deploy()
