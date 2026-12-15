"""Apache equivalents of the website's static redirect and header files."""
from pathlib import Path
import re

PUBLIC_DIR = Path(__file__).resolve().parents[1] / "public"


def apache_rules(base):
    lines = [
        "RewriteCond %{HTTP_HOST} ^www[.]pulsanalys[.]se$ [NC]",
        "RewriteRule ^ https://pulsanalys.se%{REQUEST_URI} [R=308,END]",
        "RewriteRule ^(?:data/events[.]json|utbildningar-och-forelasningar/event-[1-9][0-9]*/?|api/bokning|anmalan/?|bokning/?)$ " + base + "/booking.php [END]",
        "RewriteRule ^(?:utbildningar-och-forelasningar/pa-event-template|events[.]php|booking[.]php|booking-fields[.]json)(?:/|$) - [F,NC]",
    ]
    for page in sorted(Path("dist").rglob("index.html")):
        if not re.search(rb"__PA_(list|next|count)_", page.read_bytes()):
            continue
        route = page.relative_to("dist").as_posix().removesuffix("index.html")
        if not re.fullmatch(r"[a-zA-Z0-9_/-]*", route):
            raise ValueError("Invalid calendar route " + route)
        lines.append(f"RewriteRule ^{re.escape(route)}(?:index[.]html)?$ {base}/booking.php [END]")
    for line in (PUBLIC_DIR / "_redirects").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        source, target, status = line.split()
        if status != "301" or not re.fullmatch(r"/[a-zA-Z0-9:/_-]*", target) or "//" in target:
            raise ValueError("Unsupported redirect: " + line)
        parts, groups = [], {}
        for segment in source[1:].split("/"):
            if segment.startswith(":"):
                groups[segment] = "$" + str(len(groups) + 1)
                parts.append("([A-Za-z0-9_-]+)")
            elif segment == "*":
                parts.append(".*")
            else:
                parts.append(re.escape(segment))
        for name, value in groups.items():
            target = target.replace(name, value)
        if ":" in target:
            raise ValueError("Unbound redirect variable")
        lines.append("RewriteRule ^" + "/".join(parts) + "$ " + target + " [R=301,END]")
    lines.append("<IfModule mod_headers.c>")
    for line in (PUBLIC_DIR / "_headers").read_text().splitlines()[1:]:
        if not line.strip():
            break
        name, value = line.strip().split(": ", 1)
        if not re.fullmatch("[A-Za-z-]+", name) or '"' in value:
            raise ValueError("Unsupported response header")
        lines.append(f'Header always set {name} "{value}"')
    lines.extend(['<FilesMatch "[.](?:js|css|woff2)$">',
                  'Header set Cache-Control "public, max-age=31536000, immutable" "expr=%{REQUEST_URI} =~ m#^/_astro/#"',
                  "</FilesMatch>", "</IfModule>"])
    return "\n".join(lines)
