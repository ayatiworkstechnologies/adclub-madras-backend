"""A stand-in for Meta's Graph API, for automated tests only. Its answers have the shape of
Meta's; its figures are made up, so they must never reach a real database or a real CMS.

Used two ways:
- in-process, as the MetaClient's transport (tests/test_meta_ads.py);
- as a small local web server for the isolated browser check:
      python -m tests.meta_fixtures --port 8020
  with META_GRAPH_URL=http://127.0.0.1:8020 on an isolated API and test database.
"""

import argparse
import hashlib
import hmac
import json
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


ACCOUNT = "111"
TOKEN = "fixture-token-not-real-0123456789"
APP_SECRET = "fixture-app-secret-not-real"
APP_ID = "999"

CAMPAIGNS = [
    {"id": "120001", "name": "PGDA January Intake", "objective": "OUTCOME_LEADS", "status": "ACTIVE", "effective_status": "ACTIVE",
     "start_time": "2026-12-01T09:00:00+0530", "created_time": "2026-11-28T10:00:00+0530", "updated_time": "2026-12-10T10:00:00+0530"},
    {"id": "120002", "name": "PGDA Awareness", "objective": "OUTCOME_AWARENESS", "status": "PAUSED", "effective_status": "PAUSED",
     "start_time": "2026-12-01T09:00:00+0530", "created_time": "2026-11-28T10:00:00+0530", "updated_time": "2026-12-12T10:00:00+0530"},
]
ADSETS = [
    {"id": "230001", "name": "Chennai 21-35", "campaign_id": "120001", "status": "ACTIVE", "effective_status": "ACTIVE", "optimization_goal": "LEAD_GENERATION"},
    {"id": "230002", "name": "Tamil Nadu broad", "campaign_id": "120002", "status": "PAUSED", "effective_status": "CAMPAIGN_PAUSED", "optimization_goal": "REACH"},
]
ADS = [
    {"id": "340001", "name": "Carousel - alumni", "campaign_id": "120001", "adset_id": "230001", "status": "ACTIVE", "effective_status": "ACTIVE"},
    {"id": "340002", "name": "Video - campus", "campaign_id": "120002", "adset_id": "230002", "status": "PAUSED", "effective_status": "CAMPAIGN_PAUSED"},
]
# The days the made-up ads ran
FIRST_DAY = date(2026, 12, 1)
LAST_DAY = date(2026, 12, 20)


def day_figures(campaign_id: str, day: date) -> dict:
    """One day of one campaign (its one ad set and ad have the same figures)."""
    i = (day - FIRST_DAY).days
    if campaign_id == "120001":
        return {"spend": f"{100 + i}.25", "impressions": str(1000 + 10 * i), "reach": str(800 + 5 * i), "clicks": "50", "inline_link_clicks": "30",
                "actions": [{"action_type": "link_click", "value": "30"}, {"action_type": "lead", "value": "2"}]}
    # An awareness campaign: Meta sends no link clicks and no actions at all
    return {"spend": "50.50", "impressions": "2000", "reach": "1500", "clicks": "20"}


def _split(figures: dict, share: float) -> dict:
    out = {}
    for key, value in figures.items():
        if key == "actions":
            out[key] = [{"action_type": a["action_type"], "value": str(round(int(a["value"]) * share))} for a in value]
        elif key == "spend":
            out[key] = f"{float(value) * share:.2f}"
        else:
            out[key] = str(round(int(value) * share))
    return out


class FakeGraph:
    """Answers like Meta's Graph API. Knobs let a test make it fail."""

    def __init__(self, page_size: int = 500):
        self.page_size = page_size
        self.requests: list[tuple[str, dict]] = []
        # path fragment -> list of (status, error body) answered in turn before normal answers
        self.failures: dict[str, list[tuple[int, dict]]] = {}
        self.headers: dict[str, str] = {}
        self.token = TOKEN
        self.account = ACCOUNT
        self.scopes = ["ads_read"]

    def fail(self, fragment: str, code: int, message: str = "Failed", status: int = 400, times: int = 1, subcode: int | None = None, transient: bool = False):
        error = {"message": message, "type": "OAuthException" if code == 190 else "GraphMethodException", "code": code, "fbtrace_id": "x"}
        if subcode:
            error["error_subcode"] = subcode
        if transient:
            error["is_transient"] = True
        self.failures.setdefault(fragment, []).extend([(status, {"error": error})] * times)

    # The transport interface of MetaClient
    def __call__(self, url: str, timeout: float):
        status, body = self.answer(url)
        return status, dict(self.headers), json.dumps(body).encode()

    def answer(self, url: str) -> tuple[int, dict]:
        parts = urlsplit(url)
        path = parts.path.split("/", 2)[2] if parts.path.count("/") >= 2 else ""
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.requests.append((path, query))
        for fragment, queue in self.failures.items():
            if fragment in path + "?" + parts.query and queue:
                return queue.pop(0)
        if "appsecret_proof" in query and query["appsecret_proof"] != hmac.new(APP_SECRET.encode(), query.get("access_token", "").encode(), hashlib.sha256).hexdigest():
            return 400, {"error": {"message": "Invalid appsecret_proof provided in the API argument", "type": "GraphMethodException", "code": 100}}
        if path == "debug_token":
            if query.get("access_token") != f"{APP_ID}|{APP_SECRET}":
                return 400, {"error": {"message": "Error validating application. Invalid application ID.", "type": "OAuthException", "code": 101}}
            if query.get("input_token") != self.token:
                return 200, {"data": {"is_valid": False}}
            return 200, {"data": {"app_id": APP_ID, "type": "SYSTEM_USER", "is_valid": True, "expires_at": 0, "scopes": self.scopes}}
        if query.get("access_token") != self.token:
            return 400, {"error": {"message": "Error validating access token: Session has expired.", "type": "OAuthException", "code": 190, "error_subcode": 463}}
        if path == f"act_{self.account}":
            return 200, {"id": f"act_{self.account}", "name": "Ad Club Madras (test fixture)", "currency": "INR", "timezone_name": "Asia/Kolkata",
                         "timezone_offset_hours_utc": 5.5, "account_status": 1}
        if path.endswith("/campaigns"):
            return self._page(CAMPAIGNS, query)
        if path.endswith("/adsets"):
            return self._page(ADSETS, query)
        if path.endswith("/ads"):
            return self._page(ADS, query)
        if path.endswith("/insights"):
            return self._page(self._insights(path, query), query)
        return 400, {"error": {"message": "Unknown path", "type": "GraphMethodException", "code": 100}}

    def _page(self, items: list[dict], query: dict) -> tuple[int, dict]:
        size = min(int(query.get("limit", 25)), self.page_size)
        start = int(query.get("after", "0") or 0)
        chunk = items[start:start + size]
        body: dict = {"data": chunk}
        end = start + len(chunk)
        if end < len(items):
            body["paging"] = {"cursors": {"before": str(start), "after": str(end)}, "next": "https://graph.example/next?access_token=hidden"}
        else:
            body["paging"] = {"cursors": {"before": str(start), "after": str(end)}}
        return 200, body

    def _insights(self, path: str, query: dict) -> list[dict]:
        span = json.loads(query["time_range"])
        first, last = date.fromisoformat(span["since"]), date.fromisoformat(span["until"])
        days = [first + timedelta(days=i) for i in range((last - first).days + 1) if FIRST_DAY <= first + timedelta(days=i) <= LAST_DAY]
        scope = path.split("/")[0]
        campaigns = [c for c in CAMPAIGNS if scope in (f"act_{self.account}", c["id"])]
        if query.get("time_increment") != "1":
            # One row for the whole period: reach of distinct people, smaller than the days' sum
            if not days:
                return []
            reach = sum(int(day_figures(c["id"], d)["reach"]) for c in campaigns for d in days) // 3
            return [{"reach": str(reach), "date_start": str(first), "date_stop": str(last)}]
        level = query.get("level", "campaign")
        if level == "account":
            # The account's daily reach is less than its campaigns' added up: people overlap.
            # Like Meta, no row for a day with nothing delivered.
            out = []
            for d in days if campaigns else []:
                figures = [day_figures(c["id"], d) for c in campaigns]
                out.append({"date_start": str(d), "date_stop": str(d), "reach": str(sum(int(f["reach"]) for f in figures) * 9 // 10),
                            "spend": f"{sum(float(f['spend']) for f in figures):.2f}", "impressions": str(sum(int(f["impressions"]) for f in figures))})
            return out
        rows = []
        for c in campaigns:
            adset = next(s for s in ADSETS if s["campaign_id"] == c["id"])
            ad = next(a for a in ADS if a["campaign_id"] == c["id"])
            for d in days:
                base = {"campaign_id": c["id"], "campaign_name": c["name"], "date_start": str(d), "date_stop": str(d)}
                if level in ("adset", "ad"):
                    base |= {"adset_id": adset["id"], "adset_name": adset["name"]}
                if level == "ad":
                    base |= {"ad_id": ad["id"], "ad_name": ad["name"]}
                figures = day_figures(c["id"], d)
                if query.get("breakdowns") == "publisher_platform":
                    rows.append({**base, **_split(figures, 0.6), "publisher_platform": "facebook"})
                    rows.append({**base, **_split(figures, 0.4), "publisher_platform": "instagram"})
                else:
                    rows.append({**base, **figures})
        return rows


def serve(port: int) -> None:
    graph = FakeGraph()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            status, body = graph.answer(f"http://127.0.0.1:{port}{self.path}")
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):  # the query holds the (made-up) token
            pass

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="A stand-in for Meta's Graph API, for isolated tests only")
    parser.add_argument("--port", type=int, default=8020)
    serve(parser.parse_args().port)
