// Writes the files whose content depends on the environment:
// until launch (PUBLIC_STAGING is not "false") every page is noindex and robots.txt blocks crawling.
import { readFile, writeFile } from "node:fs/promises";

// Noindex is the default; only an explicit PUBLIC_STAGING=false (at launch) lets search engines in.
const staging = process.env.PUBLIC_STAGING !== "false";
const site = (process.env.SITE_URL ?? "https://pulsanalys.se").replace(/\/$/, "");

if (staging) {
  // Same block as the security headers: a second "/*" block would replace the first.
  const headers = await readFile("dist/_headers", "utf8");
  if (!headers.startsWith("/*\n")) throw new Error("dist/_headers must start with a /* block");
  await writeFile("dist/_headers", headers.replace("/*\n", "/*\n  X-Robots-Tag: noindex, nofollow\n"));
}
await writeFile(
  "dist/robots.txt",
  staging ? "User-agent: *\nDisallow: /\n" : `User-agent: *\nAllow: /\n\nSitemap: ${site}/sitemap-index.xml\n`,
);
console.log(`postbuild: ${staging ? "staging (noindex)" : "production"}`);

// The Content-Security-Policy blocks inline scripts. Fail the build if a page has one,
// so a script that works locally can never silently stop working on the live site.
import { readdir } from "node:fs/promises";
import { join } from "node:path";
async function* htmlFiles(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* htmlFiles(path);
    else if (entry.name.endsWith(".html")) yield path;
  }
}
const offenders = [];
for await (const file of htmlFiles("dist")) {
  const html = await readFile(file, "utf8");
  for (const [, attrs, body] of html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)) {
    if (/\bsrc=/.test(attrs) || /application\/ld\+json/.test(attrs) || !body.trim()) continue;
    offenders.push(file);
    break;
  }
}
if (offenders.length) {
  throw new Error(`Inline <script> blocked by the CSP in: ${offenders.slice(0, 5).join(", ")}${offenders.length > 5 ? " …" : ""}`);
}
console.log("postbuild: no inline scripts");
