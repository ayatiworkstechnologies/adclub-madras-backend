"""Tells the website to drop its cached copy of a page after a publish or unpublish."""

import http.client
import json
import logging
import urllib.error
import urllib.request

from app.core.config import settings
from app.modules.content.registry import Page


logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 4
ATTEMPTS = 2


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """The secret must not follow a redirect to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


# No proxies either: this is a call between our own two servers.
_opener = urllib.request.build_opener(_NoRedirects, urllib.request.ProxyHandler({}))


def refresh(page: Page) -> bool | None:
    """True when the website confirmed, False when it did not, None for a page without an
    address on the site. Never raises: the change itself is already saved."""

    if page.path is None:
        return None
    if settings.REVALIDATE_SECRET is None:
        logger.error("REVALIDATE_SECRET is not set, so the website was not told about '%s'", page.slug)
        return False

    request = urllib.request.Request(
        f"{settings.site_url}/api/revalidate",
        data=json.dumps({"page": page.slug}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.REVALIDATE_SECRET.get_secret_value()}",
        },
        method="POST",
    )
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                if response.status == 200:
                    return True
                reason = f"status {response.status}"
        except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
            reason = str(error)
        logger.error("The website did not refresh '%s' (attempt %d of %d): %s", page.slug, attempt, ATTEMPTS, reason)
    return False
