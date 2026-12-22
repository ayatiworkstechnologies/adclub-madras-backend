"""Smoke test a deployed site from outside the server: reads only, changes nothing.

    python -m scripts.smoke_test https://<site-domain>
    python -m scripts.smoke_test https://<staging-domain> --staging --user <staging user>

With --staging, the staging password is read from SMOKE_PASSWORD (never a command-line
argument), and the test also checks that the site refuses visitors without it and is marked
noindex. --insecure accepts a self-signed certificate (local tests only).

It checks the HTTPS redirect, the security headers, every public page, the sitemap and
robots.txt, the public API, one media file, the build-file cache, that the health checks
and the page-refresh hook are closed to the outside, and that a wrong login is refused
cleanly. The wrong login counts towards the per-address login limit (30 in 15 minutes); skip
it with --no-login. Exit code 0 means every check passed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit

PAGES = [
    "/", "/about", "/events", "/gallery", "/headline", "/press", "/membership", "/careers",
    "/contact", "/pgda/2026-2027", "/privacy-policy", "/terms", "/refund-cancellation", "/login",
]
# The Programmes pages answer 404 until they have content, so they are not listed. One event
# and one album page are taken from the sitemap.
SECURITY_HEADERS = [
    "strict-transport-security", "content-security-policy", "x-frame-options",
    "x-content-type-options", "referrer-policy",
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Smoke:
    def __init__(self, base: str, auth: str | None, insecure: bool):
        self.base = base.rstrip("/")
        self.auth = auth
        context = ssl.create_default_context()
        if insecure:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=context))
        self.failures = 0

    def get(self, url: str, *, auth: bool = True, method: str = "GET", body: bytes | None = None,
            headers: dict | None = None):
        if url.startswith("/"):
            url = self.base + url
        request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        if auth and self.auth:
            request.add_header("Authorization", "Basic " + base64.b64encode(self.auth.encode()).decode())
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{'  (' + detail + ')' if detail and not ok else ''}")
        if not ok:
            self.failures += 1
        return ok


def run(args) -> int:
    password = os.environ.get("SMOKE_PASSWORD")
    if args.staging and not (args.user and password):
        sys.exit("--staging needs --user and the SMOKE_PASSWORD environment variable.")
    s = Smoke(args.base, f"{args.user}:{password}" if args.staging else None, args.insecure)
    host = urlsplit(s.base).netloc

    if not args.no_http:
        status, headers, _ = s.get(f"http://{host}/about")
        s.check("http redirects to https", status == 301 and (headers.get("location") or "").startswith(f"https://{host}/about"),
                f"{status} {headers.get('location')}")

    if args.staging:
        status, _, _ = s.get("/", auth=False)
        s.check("staging refuses visitors without the password", status == 401, str(status))

    status, headers, body = s.get("/")
    if not s.check("homepage answers 200", status == 200, str(status)):
        return 1
    html = body.decode("utf-8", "replace")
    for name in SECURITY_HEADERS:
        s.check(f"header {name}", bool(headers.get(name)))
    csp = headers.get("content-security-policy") or ""
    s.check("CSP has no unsafe-eval", "unsafe-eval" not in csp)
    if args.staging:
        s.check("staging is noindex", "noindex" in (headers.get("x-robots-tag") or ""))
    else:
        s.check("production is indexable", "noindex" not in (headers.get("x-robots-tag") or ""))
    s.check("one h1 on the homepage", len(re.findall(r"<h1[\s>]", html)) == 1)

    for path in PAGES[1:]:
        status, _, page = s.get(path)
        s.check(f"page {path}", status == 200 and b"<h1" in page, str(status))

    status, _, body = s.get("/sitemap.xml")
    sitemap = body.decode("utf-8", "replace")
    s.check("sitemap uses this address", status == 200 and f"<loc>{s.base}/" in sitemap, str(status))
    status, _, body = s.get("/robots.txt")
    for section in ("events", "gallery"):
        found = re.search(rf"<loc>{re.escape(s.base)}(/{section}/[^<]+)</loc>", sitemap)
        if s.check(f"sitemap lists a /{section}/ page", bool(found)):
            status, _, page = s.get(found.group(1))
            s.check(f"page {found.group(1)}", status == 200 and b"<h1" in page, str(status))
    s.check("robots.txt names the sitemap", status == 200 and f"{s.base}/sitemap.xml".encode() in body, str(status))

    status, headers, body = s.get("/api/v1/content/homepage")
    s.check("public API returns the homepage", status == 200 and body.startswith(b"{"), str(status))
    media = re.search(r"/api/v1/media/[0-9a-f-]+/[a-z0-9_/]+", unquote(html))
    if s.check("homepage links a media file", bool(media)):
        status, headers, _ = s.get(media.group(0))
        s.check("media file is served", status == 200 and (headers.get("content-type") or "").startswith("image/"),
                f"{status} {headers.get('content-type')}")
    optimised = re.search(r'/_next/image\?url=[^"\s]+', html)
    if s.check("homepage links a resized image", bool(optimised)):
        status, headers, _ = s.get(optimised.group(0).replace("&amp;", "&"))
        s.check("resized image is served", status == 200 and (headers.get("content-type") or "").startswith("image/"),
                f"{status} {headers.get('content-type')}")
    asset = re.search(r"/_next/static/[^\"'\s)]+\.js", html)
    if s.check("homepage links a build file", bool(asset)):
        status, headers, _ = s.get(asset.group(0))
        s.check("build files cached for a year", status == 200 and "immutable" in (headers.get("cache-control") or ""),
                f"{status} {headers.get('cache-control')}")

    status, _, _ = s.get("/api/v1/health")
    s.check("health check closed to the outside", status == 403, str(status))
    status, _, _ = s.get("/api/v1/health/database")
    s.check("database health check closed to the outside", status == 403, str(status))
    status, _, _ = s.get("/api/revalidate", method="POST", body=b"{}")
    s.check("page-refresh hook closed to the outside", status == 404, str(status))

    if not args.no_login:
        status, _, body = s.get(
            "/api/v1/auth/login", method="POST",
            body=json.dumps({"email": "smoke-test@example.com", "password": "not-a-real-password"}).encode(),
            headers={"Content-Type": "application/json", "Origin": s.base},
        )
        s.check("wrong login is refused cleanly", status == 401, str(status))

    print(f"\n{'All checks passed' if not s.failures else f'{s.failures} check(s) failed'} for {s.base}")
    return 1 if s.failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base", help="the public address, e.g. https://<site-domain>")
    parser.add_argument("--staging", action="store_true", help="the site is behind the staging password")
    parser.add_argument("--user", help="staging user (password from SMOKE_PASSWORD)")
    parser.add_argument("--insecure", action="store_true", help="accept a self-signed certificate")
    parser.add_argument("--no-http", action="store_true", help="skip the http-to-https redirect check")
    parser.add_argument("--no-login", action="store_true", help="skip the wrong-login check")
    sys.exit(run(parser.parse_args()))


if __name__ == "__main__":
    main()
