"""A read-only client for the Meta Marketing API (Graph API), on Python's standard library.

It only ever sends GET requests. It follows Meta's paging cursors, slows down as the ad account's
rate-limit usage rises, retries throttled and temporary failures with backoff, and sorts every
failure into a kind the CMS can explain. The access token, the app secret and the proof made
from them never appear in an exception, a log line or a stored message: every text that leaves
this module passes through `redact`."""

import hashlib
import hmac
import json
import random
import re
import time
from collections.abc import Callable, Iterator, Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import Settings


# (status, lower-case headers, body)
Response = tuple[int, Mapping[str, str], bytes]
Transport = Callable[[str, float], Response]

TIMEOUT = 30.0
ATTEMPTS = 5
MAX_PAGES = 500
MAX_BODY = 20 * 1024 * 1024
# Usage of the account's rate limit, in percent: slow down past the first, stop past the second.
SLOW_DOWN_AT = 75
STOP_AT = 95


class Kind:
    TOKEN = "token"  # expired, revoked or wrong: someone must make a new one
    PERMISSION = "permission"  # the token may not read this account
    THROTTLED = "throttled"  # Meta's rate limits
    UNAVAILABLE = "unavailable"  # network, timeouts, Meta's own temporary errors
    TOO_MUCH = "too_much"  # ask for a shorter period
    INVALID = "invalid"  # anything else Meta refused
    CONFIG = "config"  # not set up on this server


MESSAGES = {
    Kind.TOKEN: "Meta does not accept the access token. Make a new system-user token and enter it in Integration Settings (or the server's settings file, if it is set there).",
    Kind.PERMISSION: "The token may not read this ad account. Give the system user the ad account with View performance, and the ads_read permission.",
    Kind.THROTTLED: "Meta asked the CMS to slow down. The figures will be fetched again at the next sync.",
    Kind.UNAVAILABLE: "Meta could not be reached. The figures will be fetched again at the next sync.",
    Kind.TOO_MUCH: "Meta asked for a shorter period.",
    Kind.INVALID: "Meta refused the request.",
    Kind.CONFIG: "Meta Ads is not connected yet.",
}


class MetaError(Exception):
    def __init__(self, kind: str, detail: str = "", code: int | None = None, subcode: int | None = None, wait: float | None = None):
        self.kind = kind
        self.detail = detail  # already redacted
        self.code = code
        self.subcode = subcode
        self.wait = wait  # seconds Meta said to wait, when it said
        super().__init__(self.message)

    @property
    def message(self) -> str:
        text = MESSAGES[self.kind]
        if self.detail and self.kind in (Kind.INVALID, Kind.PERMISSION, Kind.TOKEN):
            text = f"{text} Meta said: {self.detail}"
        if self.code is not None:
            text = f"{text} (code {self.code}{f'/{self.subcode}' if self.subcode else ''})"
        return text[:500]


def urllib_transport(url: str, timeout: float) -> Response:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "adclub-cms"})
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 (https only, by settings)
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(MAX_BODY)
    except HTTPError as error:
        body = error.read(MAX_BODY) if error.fp else b""
        return error.code, {k.lower(): v for k, v in (error.headers or {}).items()}, body
    except (URLError, TimeoutError, OSError):
        # Not chained: the original error can hold the address, and the address holds the token.
        raise MetaError(Kind.UNAVAILABLE) from None


_QUERY_SECRET = re.compile(r"(access_token|appsecret_proof|client_secret|input_token)=[^&\s\"']+", re.IGNORECASE)


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def classify(error: Mapping[str, Any], status: int, redact: Callable[[str], str]) -> MetaError:
    code = error.get("code") if isinstance(error.get("code"), int) else None
    subcode = error.get("error_subcode") if isinstance(error.get("error_subcode"), int) else None
    detail = redact(str(error.get("error_user_msg") or error.get("message") or ""))[:240]
    if code in (102, 190, 463, 467) or error.get("type") == "OAuthException" and code in (None, 190):
        return MetaError(Kind.TOKEN, detail, code, subcode)
    if code in (4, 17, 32, 613) or (code is not None and 80000 <= code <= 80014):
        return MetaError(Kind.THROTTLED, detail, code, subcode)
    if code in (3, 10) or (code is not None and 200 <= code <= 299) or (code == 100 and subcode == 3191001):
        return MetaError(Kind.PERMISSION, detail, code, subcode)
    if "reduce the amount of data" in detail.lower():
        return MetaError(Kind.TOO_MUCH, detail, code, subcode)
    if code in (1, 2) or error.get("is_transient") or status >= 500:
        return MetaError(Kind.UNAVAILABLE, detail, code, subcode)
    return MetaError(Kind.INVALID, detail, code, subcode)


class MetaClient:
    def __init__(self, config: Settings | None = None, transport: Transport | None = None, sleep: Callable[[float], None] = time.sleep, attempts: int = ATTEMPTS, timeout: float = TIMEOUT):
        if config is None:
            from app.modules.meta_ads import credentials  # the settings file, or the details entered in the CMS

            config = credentials.current()
        self.config = config
        self.transport = transport or urllib_transport
        self.sleep = sleep
        self.attempts = attempts
        self.timeout = timeout
        self.usage = 0.0  # highest rate-limit usage Meta last reported, in percent
        self._reset_after = 0.0
        self.calls = 0

    # --- Secrets ---------------------------------------------------------------------------

    @property
    def _token(self) -> str:
        return self.config.META_ACCESS_TOKEN.get_secret_value()

    @property
    def _app_secret(self) -> str:
        return self.config.META_APP_SECRET.get_secret_value()

    def _proof(self, token: str) -> str:
        return hmac.new(self._app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()

    def redact(self, text: str) -> str:
        text = _QUERY_SECRET.sub(r"\1=[hidden]", text)
        secrets = [self._token, self._app_secret]
        if self._token and self._app_secret:
            secrets.append(self._proof(self._token))
        for secret in secrets:
            if secret and len(secret) >= 6:
                text = text.replace(secret, "[hidden]")
        return text

    @property
    def account(self) -> str:
        return f"act_{self.config.META_AD_ACCOUNT_ID}"

    # --- Requests --------------------------------------------------------------------------

    def _watch(self, headers: Mapping[str, str]) -> None:
        """Reads the rate-limit usage Meta reports with every answer."""
        usage, wait = 0.0, 0.0
        for name in ("x-ad-account-usage", "x-fb-ads-insights-throttle", "x-business-use-case-usage", "x-app-usage"):
            raw = headers.get(name)
            if not raw:
                continue
            try:
                found = json.loads(raw)
            except ValueError:
                continue
            entries = [found] if isinstance(found, dict) and name != "x-business-use-case-usage" else []
            if name == "x-business-use-case-usage" and isinstance(found, dict):
                entries = [e for value in found.values() if isinstance(value, list) for e in value if isinstance(e, dict)]
            for e in entries:
                for key in ("acc_id_util_pct", "app_id_util_pct", "call_count", "total_cputime", "total_time"):
                    usage = max(usage, _number(e.get(key)))
                wait = max(wait, _number(e.get("estimated_time_to_regain_access")) * 60, _number(e.get("reset_time_duration")))
        self.usage = usage
        self._reset_after = wait

    def _before(self) -> None:
        if self.usage >= STOP_AT:
            if 0 < self._reset_after <= 60:
                self.sleep(self._reset_after)
                self.usage = 0.0
            else:
                raise MetaError(Kind.THROTTLED, wait=self._reset_after or None)
        elif self.usage >= SLOW_DOWN_AT:
            self.sleep(2 + (self.usage - SLOW_DOWN_AT) / 2)

    def get(self, path: str, params: Mapping[str, Any] | None = None, token: str | None = None) -> dict:
        """One GET, retried while Meta is throttling or briefly unavailable."""
        if not (self._token and self.config.META_AD_ACCOUNT_ID):
            raise MetaError(Kind.CONFIG)
        token = token or self._token
        query = {k: (json.dumps(v, separators=(",", ":")) if isinstance(v, (dict, list)) else v) for k, v in (params or {}).items()}
        query["access_token"] = token
        if self._app_secret and token == self._token:
            query["appsecret_proof"] = self._proof(token)
        url = f"{self.config.META_GRAPH_URL}/{self.config.META_API_VERSION}/{path.lstrip('/')}?{urlencode(query)}"
        for attempt in range(self.attempts):
            self._before()
            self.calls += 1
            try:
                status, headers, body = self.transport(url, self.timeout)
            except MetaError as error:
                failure = error
            else:
                self._watch(headers)
                try:
                    data = json.loads(body or b"{}")
                except ValueError:
                    data = None
                if status == 200 and isinstance(data, dict) and "error" not in data:
                    return data
                if isinstance(data, dict) and isinstance(data.get("error"), dict):
                    failure = classify(data["error"], status, self.redact)
                else:
                    failure = MetaError(Kind.UNAVAILABLE if status >= 500 or status == 429 else Kind.INVALID, f"HTTP {status}")
            if failure.kind not in (Kind.THROTTLED, Kind.UNAVAILABLE) or attempt == self.attempts - 1:
                raise failure
            if failure.wait and failure.wait > 300:
                raise failure  # Meta asked for a long pause: the next scheduled run will pick up
            self.sleep(min(120.0, failure.wait or (2 ** attempt) * 3) + random.uniform(0, 1))
        raise MetaError(Kind.UNAVAILABLE)  # not reached

    def pages(self, path: str, params: Mapping[str, Any] | None = None) -> Iterator[dict]:
        """Every item of a list, following Meta's `after` cursors."""
        params = {"limit": 200, **(params or {})}
        after: str | None = None
        for _ in range(MAX_PAGES):
            data = self.get(path, {**params, **({"after": after} if after else {})})
            items = data.get("data")
            if not isinstance(items, list):
                raise MetaError(Kind.INVALID, "The answer had no list of results")
            yield from (i for i in items if isinstance(i, dict))
            paging = data.get("paging") if isinstance(data.get("paging"), dict) else {}
            cursors = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
            after = cursors.get("after")
            if not paging.get("next") or not after:
                return
        raise MetaError(Kind.INVALID, "More pages than expected")

    def debug_token(self) -> dict | None:
        """What Meta knows of the token: valid or not, its expiry and scopes. Needs the app ID
        and secret; None without them."""
        if not (self.config.META_APP_ID and self._app_secret):
            return None
        data = self.get("debug_token", {"input_token": self._token}, token=f"{self.config.META_APP_ID}|{self._app_secret}")
        return data.get("data") if isinstance(data.get("data"), dict) else None
