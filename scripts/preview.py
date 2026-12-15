"""Publish exclusively to a dedicated preview webroot on one.com."""
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import onecom as m

HOST = "preview.pulsanalys.se"
URL = "https://" + HOST
PREFIX = b"# PulsAnalys preview-"
CALENDAR = "/utbildningar-och-forelasningar/"


def select_root(s):
    parent = PurePosixPath(m.ROOT).parent
    target = str(parent / "90d6938d")
    s.chdir(target)
    if s.normalize(".") != target or target == m.ROOT:
        raise ValueError("Refusing shared or unexpected webroot")
    if any(m.exists(s, path) for path in ("wp-config.php", "onecom-target.txt")):
        raise ValueError("Refusing production directory")


def verify_domain(s):
    token = secrets.token_hex(24)
    name = "preview-check-" + secrets.token_hex(12) + ".txt"
    m.write(s, name, token.encode(), 0o644)
    try:
        status, _, body = m.get("/" + name)
        if status != 200 or body != token.encode():
            raise ValueError("Check preview domain, TLS and webroot")
    finally:
        s.remove(name)


def locate_private(s):
    # The SSH home alias may not exist inside the web PHP environment.
    home = PurePosixPath(m.PRIVATE)
    customer = PurePosixPath(m.ROOT).parent.parent
    paths = [str(home), str(customer / "users" / home.parent.name / home.name)]
    name = "preview-check-" + secrets.token_hex(12)
    token = secrets.token_hex(24)
    probe = name + ".php"
    # This file contains no credentials. Compare hashes of a temporary marker only.
    php = """<?php
    header('Cache-Control: no-store');
    if (!extension_loaded('pdo_mysql')) exit('pdo');
    foreach (%s as $i => $path) {
        if (@hash_file('sha256', $path . '/%s') === '%s') exit('ok-' . $i);
    }
    exit('private');
    """ % (json.dumps(paths), name, m.hashlib.sha256(token.encode()).hexdigest())
    marker = m.PRIVATE + "/" + name
    m.write(s, marker, token.encode())
    try:
        m.write(s, probe, php.encode(), 0o644)
        try:
            code, _, body = m.get("/" + probe)
        finally:
            s.remove(probe)
    finally:
        s.remove(marker)
    if code == 200 and body in (b"ok-0", b"ok-1"):
        return paths[int(body[-1:])]
    if body == b"pdo":
        raise RuntimeError("Enable PDO MySQL on the preview subdomain")
    if body == b"private":
        raise RuntimeError("Web PHP cannot read the private SSH home through either alias")
    raise RuntimeError(f"Web PHP probe failed with HTTP {code}")


def verify_pages(version):
    for path in ("/", CALENDAR):
        code, _, body = m.get(path)
        if code != 200 or b"__PA_" in body or not body.endswith(f"<!--pa-release:{version}-->".encode()):
            unresolved = b"__PA_" in body
            api_status = m.get("/data/events.json")[0]
            raise RuntimeError(f"{path} HTTP {code}, unresolved placeholders={unresolved}, API HTTP {api_status}")
    status, _, body = m.get("/data/events.json")
    events = json.loads(body)
    if status != 200 or not isinstance(events, list) or not events:
        raise RuntimeError("Expected upcoming events")
    for event in events:
        if not re.fullmatch(r"event-[1-9][0-9]*", event["slug"]):
            raise RuntimeError("Unexpected event identifier")
    code, _, detail = m.get(CALENDAR + events[0]["slug"] + "/")
    if code != 200 or b'data-preview="yes"' not in detail or b"__PA_" in detail:
        raise RuntimeError("Preview form unavailable")
    if m.get("/api/bokning")[:2] != (405, "GET, HEAD"):
        raise RuntimeError("Preview booking guard missing")
    print("Read-only preview verified:", URL, "Upcoming events:", len(events))


def main():
    if m.required("SITE_URL") != URL or any(m.required(k) != "true" for k in
            ("PUBLIC_PREVIEW", "PUBLIC_STAGING", "PUBLIC_ONECOM_EVENTS")):
        raise ValueError("Preview environment required")
    version = m.required("GITHUB_RUN_ID") + "-" + m.required("GITHUB_RUN_ATTEMPT")
    if not re.fullmatch(m.ID, version) or not re.fullmatch(r"[a-zA-Z0-9_]+", m.required("DB_NAME")):
        raise ValueError("Invalid run or database name")
    version = "preview-" + version
    if b'data-preview="yes"' not in Path("dist" + CALENDAR + "pa-event-template/index.html").read_bytes():
        raise ValueError("Expected test-only form")
    m.URL = URL
    with m.session() as (s, _):
        select_root(s)
        previous = m.read(s, m.RULES) if m.exists(s, m.RULES) else None
        if previous is not None and not previous.startswith(PREFIX):
            raise ValueError("Refusing unmanaged preview rules")
        verify_domain(s)
        private = locate_private(s)
        rules = m.rules(version).replace(b"RewriteEngine On", b"""RewriteEngine On
RewriteCond %{HTTP_HOST} !^preview[.]pulsanalys[.]se$ [NC,OR]
RewriteCond %{REQUEST_METHOD} !^(GET|HEAD)$
RewriteRule ^ - [F,END]
Header always set X-Robots-Tag "noindex, nofollow"
RewriteRule ^preview-check-[a-f0-9]{24}[.](?:txt|php)$ - [END]""", 1)
        if previous is None:
            previous = PREFIX + b"guard\nRewriteEngine On\nRewriteRule ^pa-releases(?:/|$) - [F,NC]\n"
            m.write(s, m.RULES, previous, 0o644)
        m.upload(s, version, preview=True, php_private=private)
        if (m.read(s, m.RULES) if m.exists(s, m.RULES) else None) != previous:
            raise RuntimeError("Preview routing changed during upload")
        m.switch(s, rules)
        try:
            verify_pages(version)
        except Exception:
            m.switch(s, previous)
            raise


if __name__ == "__main__":
    main()
