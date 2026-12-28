"""Meta Ads reporting: the read-only client, the sync, the reports and the CMS endpoints.
Meta is never called: every test talks to the stand-in in tests/meta_fixtures.py."""

import csv
import io
import json
import logging
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update

from app.core.config import settings
from app.modules.audit.model import AuditLog
from app.modules.enquiries.model import Enquiry
from app.modules.meta_ads import credentials, reports, sync
from app.modules.meta_ads.client import Kind, MetaClient, MetaError
from app.modules.meta_ads.model import (
    ALL_PLATFORMS,
    Level,
    MetaAccount,
    MetaAd,
    MetaAdSet,
    MetaCampaign,
    MetaCredentials,
    MetaInsight,
    MetaSyncRun,
    RunKind,
    RunStatus,
)
from tests import meta_fixtures as fx
from tests.test_enquiries import PERSON


META = "/api/v1/admin/meta"
SUBMIT = "/api/v1/enquiries/pgda"
DECEMBER = (date(2026, 12, 1), date(2026, 12, 20))


@pytest.fixture
def graph(monkeypatch):
    """Meta Ads set up, against the stand-in. Waits are recorded, not slept."""
    monkeypatch.setattr(settings, "META_ACCESS_TOKEN", SecretStr(fx.TOKEN))
    monkeypatch.setattr(settings, "META_APP_SECRET", SecretStr(fx.APP_SECRET))
    monkeypatch.setattr(settings, "META_APP_ID", fx.APP_ID)
    monkeypatch.setattr(settings, "META_AD_ACCOUNT_ID", fx.ACCOUNT)
    fake = fx.FakeGraph()
    fake.slept = []

    def client(**options):
        return MetaClient(transport=fake, sleep=fake.slept.append, **options)

    fake.client = client
    # Sync Now and the live reach use the stand-in too
    monkeypatch.setattr(sync, "MetaClient", lambda **o: client(**o))
    monkeypatch.setattr("app.modules.meta_ads.router.MetaClient", lambda **o: client(**o))
    return fake


def backfill(fake, first=DECEMBER[0], last=DECEMBER[1]) -> MetaSyncRun:
    return sync.sync(RunKind.BACKFILL, first, last, client=fake.client())


def count(db, model, *where) -> int:
    db.rollback()
    return db.scalar(select(func.count()).select_from(model).where(*where))


def send(client, n, **changes):
    person = {**PERSON, "email": f"meta{n}@example.com", "mobile": f"98411{n:05d}", "name": f"Meta Lead {chr(65 + n)}"}
    answer = client.post(SUBMIT, json={**person, **changes})
    assert answer.status_code in (200, 201), answer.text
    return answer


def received_on(db, day: date) -> None:
    """Moves the newest enquiry to noon, India time, on `day`."""
    newest = db.scalar(select(func.max(Enquiry.id)))
    db.execute(update(Enquiry).where(Enquiry.id == newest).values(created_at=datetime(day.year, day.month, day.day, 6, 30)))
    db.commit()


@pytest.fixture
def admin(make_user, login):
    make_user("admin")
    assert login().status_code == 200


# --- Not set up --------------------------------------------------------------------------------

def test_not_set_up_shows_not_connected_and_calls_nothing(client, admin):
    status = client.get(f"{META}/status").json()
    assert status["state"] == "not_configured" and status["configured"] is False and status["account"] is None
    assert status["api_version"] == "v27.0"
    report = client.get(f"{META}/report").json()
    assert report["campaigns"] == [] and report["platforms"] == []
    # Nothing is stored, so nothing shows as zero
    assert report["totals"]["spend"] is None and report["totals"]["impressions"] is None and report["reach"] is None
    assert all(p["synced"] is False and p["spend"] is None for p in report["daily"])
    assert client.post(f"{META}/sync").status_code == 409


def test_the_script_does_nothing_until_set_up(capsys, monkeypatch):
    from scripts import meta_sync

    monkeypatch.setattr("sys.argv", ["meta_sync"])
    assert meta_sync.main() == 0
    assert "not set up" in capsys.readouterr().out


def test_the_graph_address_must_be_meta_in_production():
    from app.core.config import Settings

    with pytest.raises(ValueError):
        Settings(APP_ENV="production", SESSION_COOKIE_SECURE=True, META_GRAPH_URL="http://127.0.0.1:8020")
    with pytest.raises(ValueError):
        Settings(META_GRAPH_URL="http://graph.example.com")
    assert Settings(META_AD_ACCOUNT_ID="act_123").META_AD_ACCOUNT_ID == "123"
    with pytest.raises(ValueError):
        Settings(META_AD_ACCOUNT_ID="act_12x")


# --- Sync --------------------------------------------------------------------------------------

def test_a_sync_stores_the_account_its_campaigns_and_daily_results(db, graph):
    run = backfill(graph)
    assert run.status == RunStatus.SUCCEEDED and run.rows > 0
    account = db.scalar(select(MetaAccount))
    assert (account.account_id, account.currency, account.timezone_name, account.timezone_offset_minutes) == ("111", "INR", "Asia/Kolkata", 330)
    assert (account.synced_from, account.synced_to) == DECEMBER
    assert account.token_scopes == ["ads_read"] and account.token_never_expires is True
    assert count(db, MetaCampaign) == 2 and count(db, MetaAdSet) == 2 and count(db, MetaAd) == 2
    # 20 days of 2 campaigns, at each level, and 2 platforms for the campaigns
    assert count(db, MetaInsight, MetaInsight.level == Level.CAMPAIGN, MetaInsight.platform == ALL_PLATFORMS) == 40
    assert count(db, MetaInsight, MetaInsight.level == Level.CAMPAIGN, MetaInsight.platform != ALL_PLATFORMS) == 80
    assert count(db, MetaInsight, MetaInsight.level == Level.AD) == 40
    first = db.scalar(select(MetaInsight).where(MetaInsight.object_id == "120001", MetaInsight.day == DECEMBER[0], MetaInsight.platform == ALL_PLATFORMS))
    assert (first.spend, first.impressions, first.link_clicks, first.leads) == (Decimal("100.25"), 1000, 30, 2)
    # Missing in Meta's answer: stored as missing, not as 0
    awareness = db.scalar(select(MetaInsight).where(MetaInsight.object_id == "120002", MetaInsight.day == DECEMBER[0], MetaInsight.platform == ALL_PLATFORMS))
    assert awareness.link_clicks is None and awareness.leads is None and awareness.actions is None
    # Every call was a read, and carried the app secret proof
    assert all("appsecret_proof" in q for path, q in graph.requests if path != "debug_token")


def test_every_page_of_a_long_list_is_read(db, graph):
    graph.page_size = 7
    run = backfill(graph)
    assert run.status == RunStatus.SUCCEEDED
    assert count(db, MetaInsight, MetaInsight.level == Level.CAMPAIGN, MetaInsight.platform == ALL_PLATFORMS) == 40
    assert any("after" in q for _, q in graph.requests)


def test_a_second_sync_replaces_the_days_it_reads_again(db, graph):
    backfill(graph)
    before = count(db, MetaInsight)
    backfill(graph, date(2026, 12, 10), date(2026, 12, 15))
    assert count(db, MetaInsight) == before
    account = db.scalar(select(MetaAccount))
    assert (account.synced_from, account.synced_to) == DECEMBER


def test_long_periods_are_read_30_days_at_a_time(db, graph):
    run = backfill(graph, date(2026, 10, 1), date(2026, 12, 20))
    assert run.status == RunStatus.SUCCEEDED
    spans = {json.loads(q["time_range"])["since"] for p, q in graph.requests if p.endswith("/insights")}
    assert spans == {"2026-10-01", "2026-10-31", "2026-11-30"}


def test_meta_asking_for_less_data_halves_the_period(db, graph):
    graph.fail("level=campaign", 1, "Please reduce the amount of data you're asking for, then retry your request", times=1)
    run = backfill(graph)
    assert run.status == RunStatus.SUCCEEDED
    assert count(db, MetaInsight, MetaInsight.level == Level.CAMPAIGN, MetaInsight.platform == ALL_PLATFORMS) == 40


def test_throttling_is_waited_out_and_retried(db, graph):
    graph.fail("/campaigns", 17, "User request limit reached", subcode=2446079, times=2)
    run = backfill(graph)
    assert run.status == RunStatus.SUCCEEDED
    assert len(graph.slept) == 2


def test_high_usage_slows_the_sync_down_and_stops_it_near_the_limit(db, graph):
    graph.headers = {"x-business-use-case-usage": json.dumps({fx.ACCOUNT: [{"type": "ads_insights", "call_count": 80, "total_cputime": 10, "total_time": 10, "estimated_time_to_regain_access": 0}]})}
    assert backfill(graph).status == RunStatus.SUCCEEDED
    assert graph.slept and all(0 < s < 10 for s in graph.slept)
    graph.headers = {"x-ad-account-usage": json.dumps({"acc_id_util_pct": 99, "reset_time_duration": 900})}
    run = backfill(graph)
    assert run.status == RunStatus.FAILED and run.error_code == Kind.THROTTLED


def test_an_expired_token_keeps_the_stored_figures_and_asks_for_a_new_one(client, db, graph, admin):
    backfill(graph)
    before = count(db, MetaInsight)
    graph.token = "a-newer-token-the-server-does-not-have"
    run = backfill(graph)
    assert run.status == RunStatus.FAILED and run.error_code == Kind.TOKEN
    assert count(db, MetaInsight) == before
    status = client.get(f"{META}/status").json()
    assert status["state"] == "needs_reconnecting"
    assert "new system-user token" in status["last_error"]
    assert status["last_success_at"] is not None
    # The figures from before are still reported
    assert client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).json()["totals"]["impressions"] > 0


def test_an_outage_keeps_the_last_good_figures(db, graph):
    backfill(graph)
    before = [(r.object_id, r.day, r.platform, r.spend) for r in db.scalars(select(MetaInsight).order_by(MetaInsight.id))]
    graph.fail("level=ad&", 2, "Service temporarily unavailable", status=503, times=10, transient=True)
    run = backfill(graph)
    assert run.status == RunStatus.FAILED and run.error_code == Kind.UNAVAILABLE
    assert [(r.object_id, r.day, r.platform, r.spend) for r in db.scalars(select(MetaInsight).order_by(MetaInsight.id))] == before
    assert len(graph.slept) == 4  # five tries


def test_a_sync_cut_short_keeps_the_newer_periods_it_finished(db, graph):
    graph.fail("2026-10-01", 2, "Service temporarily unavailable", status=503, times=10, transient=True)
    run = backfill(graph, date(2026, 10, 1), date(2026, 12, 20))
    assert run.status == RunStatus.PARTIAL and run.error_code == Kind.UNAVAILABLE
    account = db.scalar(select(MetaAccount))
    assert (account.synced_from, account.synced_to) == (date(2026, 10, 31), DECEMBER[1])
    assert count(db, MetaInsight, MetaInsight.level == Level.AD) == 40


def test_another_ad_account_replaces_the_figures_of_the_last(db, graph, monkeypatch):
    backfill(graph)
    monkeypatch.setattr(settings, "META_AD_ACCOUNT_ID", "222")
    graph.account = "222"
    backfill(graph, date(2026, 12, 1), date(2026, 12, 2))
    assert [a.account_id for a in db.scalars(select(MetaAccount))] == ["222"]
    assert count(db, MetaInsight, MetaInsight.day > date(2026, 12, 2)) == 0


def test_one_sync_at_a_time(db, graph):
    sync.start(db, RunKind.SCHEDULED, *DECEMBER)
    with pytest.raises(sync.AlreadyRunning):
        sync.sync(RunKind.SCHEDULED, client=graph.client())
    # A run left "running" by a restart is closed after two hours
    db.execute(update(MetaSyncRun).values(started_at=datetime(2026, 1, 1)))
    db.commit()
    assert backfill(graph).status == RunStatus.SUCCEEDED
    assert db.scalar(select(MetaSyncRun).order_by(MetaSyncRun.id)).status == RunStatus.FAILED


# --- Secrets -----------------------------------------------------------------------------------

def test_no_token_or_secret_ever_leaves_the_server(client, db, graph, admin, caplog):
    caplog.set_level(logging.DEBUG)
    graph.fail("/adsets", 100, f"Invalid parameter access_token={fx.TOKEN} and {fx.APP_SECRET}")
    run = backfill(graph)
    assert run.status == RunStatus.FAILED and run.error_code == Kind.INVALID
    assert fx.TOKEN not in run.message and fx.APP_SECRET not in run.message and "[hidden]" in run.message
    backfill(graph)
    answers = [
        client.get(f"{META}/status").text,
        client.get(f"{META}/settings").text,
        client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).text,
        client.get(f"{META}/campaigns/120001", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).text,
        client.get(f"{META}/report/export", params={"format": "csv"}).content.decode("utf-8-sig"),
    ]
    stored = " ".join(r.message for r in db.scalars(select(MetaSyncRun)))
    for text in [*answers, stored, caplog.text]:
        assert fx.TOKEN not in text and fx.APP_SECRET not in text
    client_ = graph.client()
    assert client_.redact(f"x?access_token={fx.TOKEN}&appsecret_proof=abc") == "x?access_token=[hidden]&appsecret_proof=[hidden]"


def test_a_token_without_access_to_the_account_stores_nothing_and_says_what_to_grant(client, db, graph, admin):
    graph.fail(f"act_{fx.ACCOUNT}?", 200, "(#200) Ad account owner has NOT grant ads_management or ads_read permission")
    run = backfill(graph)
    assert run.status == RunStatus.FAILED and run.error_code == Kind.PERMISSION
    assert count(db, MetaCampaign) == 0 and count(db, MetaInsight) == 0
    status = client.get(f"{META}/status").json()
    assert "ads_read" in status["last_error"] and status["last_success_at"] is None


def test_an_account_without_campaigns_syncs_and_reports_no_campaigns(client, db, graph, admin, monkeypatch):
    for name in ("CAMPAIGNS", "ADSETS", "ADS"):
        monkeypatch.setattr(fx, name, [])
    run = backfill(graph)
    assert run.status == RunStatus.SUCCEEDED and count(db, MetaCampaign) == 0 and count(db, MetaInsight) == 0
    r = client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).json()
    assert r["campaigns"] == [] and r["complete"] is True
    # Synced days with nothing delivered: nothing was spent; the ratios have nothing to divide by
    t = r["totals"]
    assert (t["spend"], t["impressions"], t["link_clicks"]) == (0, 0, 0)
    assert t["ctr"] is None and t["cpc"] is None and t["meta_leads"] is None and t["cost_per_enrolment"] is None


def test_a_mistyped_utm_campaign_is_not_credited_to_any_campaign(client, db, graph, admin):
    backfill(graph)
    send(client, 1, utm_source="fb", utm_campaign="pgda janaury intake")
    received_on(db, date(2026, 12, 5))
    r = client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).json()
    assert r["totals"]["website_leads"] == 0
    # Still a PGDA lead, with its campaign as sent, until staff link that name to a campaign
    lead = db.scalar(select(Enquiry).order_by(Enquiry.id.desc()))
    assert (lead.source, lead.utm_campaign, lead.meta_campaign_id) == ("pgda", "pgda janaury intake", "")


def test_an_unreachable_meta_never_shows_the_address(graph, monkeypatch):
    def broken(url, timeout):
        from app.modules.meta_ads.client import urllib_transport

        return urllib_transport("http://127.0.0.1:9/never?access_token=" + fx.TOKEN, 0.5)

    c = MetaClient(transport=broken, sleep=lambda s: None, attempts=1)
    with pytest.raises(MetaError) as caught:
        c.get("act_111")
    assert caught.value.kind == Kind.UNAVAILABLE and caught.value.__cause__ is None
    assert fx.TOKEN not in str(caught.value)


def test_the_token_scopes_are_checked(client, db, graph, admin):
    graph.scopes = ["ads_management", "ads_read"]
    backfill(graph)
    status = client.get(f"{META}/status").json()
    assert status["scopes"] == ["ads_management", "ads_read"]
    assert any("ads_management" in w for w in status["warnings"])


# --- Website leads -----------------------------------------------------------------------------

def test_meta_ids_in_the_link_are_kept_with_the_enquiry(client, db):
    send(client, 1, utm_source="ig", utm_campaign="PGDA January Intake", meta_campaign_id="120001", meta_adset_id="230001", meta_ad_id="340001")
    send(client, 2, meta_campaign_id="12x<script>", meta_adset_id=" 230001 ", meta_ad_id="9" * 26)
    first, second = db.scalars(select(Enquiry).order_by(Enquiry.id)).all()
    assert (first.utm_source, first.utm_campaign, first.meta_campaign_id, first.meta_adset_id, first.meta_ad_id) == ("ig", "PGDA January Intake", "120001", "230001", "340001")
    # Not an ID: dropped, and the enquiry is still taken
    assert (second.meta_campaign_id, second.meta_adset_id, second.meta_ad_id) == ("", "230001", "")
    assert client.post(SUBMIT, json={**PERSON, "email": "x@example.com", "fbclid": "abc"}).status_code == 422


@pytest.fixture
def website_leads(client, db):
    """Four PGDA enquiries in December: two from Meta by ID (one enrolled), one by the campaign's
    name, one from a newsletter, and one in spam."""
    send(client, 1, utm_source="ig", meta_campaign_id="120001", meta_adset_id="230001", meta_ad_id="340001")
    received_on(db, date(2026, 12, 3))
    send(client, 2, utm_source="fb", meta_campaign_id="120001", meta_adset_id="230001", meta_ad_id="340001")
    received_on(db, date(2026, 12, 4))
    db.execute(update(Enquiry).where(Enquiry.id == db.scalar(select(func.max(Enquiry.id)))).values(lead_status="enrolled"))
    db.commit()
    send(client, 3, utm_source="facebook", utm_campaign="pgda january intake")
    received_on(db, date(2026, 12, 5))
    send(client, 4, utm_source="newsletter", utm_campaign="dec-mailer")
    received_on(db, date(2026, 12, 6))
    send(client, 5, meta_campaign_id="120001")
    received_on(db, date(2026, 12, 6))
    db.execute(update(Enquiry).where(Enquiry.id == db.scalar(select(func.max(Enquiry.id)))).values(status="spam"))
    db.commit()


def test_the_report_counts_website_leads_by_their_current_stage(client, db, graph, admin, website_leads):
    backfill(graph)
    first, _, third, newsletter = db.scalars(select(Enquiry.id).where(Enquiry.status != "spam").order_by(Enquiry.id)).all()
    for enquiry_id, stage in ((first, "contacted"), (third, "applied"), (newsletter, "follow_up")):
        db.execute(update(Enquiry).where(Enquiry.id == enquiry_id).values(lead_status=stage))
    db.commit()
    r = client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).json()
    t = r["totals"]
    # The newsletter lead is not from Meta: its stage is not counted here
    assert (t["website_leads"], t["contacted"], t["follow_up"], t["applied"], t["enrolled"]) == (3, 1, 0, 1, 1)
    assert t["cost_per_enrolment"] == round(t["spend"], 2)
    jan, awareness = r["campaigns"]
    assert jan["metrics"]["cost_per_enrolment"] == round(jan["metrics"]["spend"], 2)
    # No enrolments: nothing to divide by, so no figure rather than 0
    assert awareness["metrics"]["enrolled"] == 0 and awareness["metrics"]["cost_per_enrolment"] is None


def test_the_report_keeps_meta_and_website_leads_apart(client, db, graph, admin, website_leads):
    backfill(graph)
    r = client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20"}).json()
    t = r["totals"]
    jan_spend = sum(100.25 + i for i in range(20))
    spend = round(jan_spend + 20 * 50.5, 2)
    assert t["spend"] == spend
    assert t["impressions"] == sum(1000 + 10 * i for i in range(20)) + 20 * 2000
    # Only the lead campaign reports link clicks and leads
    assert t["link_clicks"] == 600 and t["meta_leads"] == 40
    assert t["ctr"] == round(600 / t["impressions"], 6)
    assert t["cpc"] == round(spend / 600, 2)
    assert t["meta_cpl"] == round(spend / 40, 2)
    # Website: 3 from Meta ads (by ID twice, by name once), 1 enrolled; the newsletter and spam are not
    assert (t["website_leads"], t["enrolled"]) == (3, 1)
    assert t["website_cpl"] == round(spend / 3, 2)
    assert t["conversion"] == round(1 / 3, 4)
    # Reach of the whole period, from Meta, not the days added up
    assert r["reach"] == sum(800 + 5 * i + 1500 for i in range(20)) // 3 and r["reach_as_of"]
    assert (r["currency"], r["timezone"], r["complete"]) == ("INR", "Asia/Kolkata", True)

    jan, awareness = r["campaigns"]
    assert (jan["id"], jan["name"], jan["objective"], jan["status"], jan["adsets"], jan["ads"]) == ("120001", "PGDA January Intake", "OUTCOME_LEADS", "ACTIVE", 1, 1)
    assert (jan["metrics"]["website_leads"], jan["metrics"]["meta_leads"]) == (3, 40)
    assert awareness["metrics"]["link_clicks"] is None and awareness["metrics"]["meta_leads"] is None
    assert awareness["metrics"]["meta_cpl"] is None and awareness["metrics"]["cpc"] is None and awareness["metrics"]["website_cpl"] is None

    platforms = {p["key"]: p for p in r["platforms"]}
    assert set(platforms) == {"facebook", "instagram"}
    assert platforms["facebook"]["metrics"]["website_leads"] == 2 and platforms["instagram"]["metrics"]["website_leads"] == 1

    days = {p["start"]: p for p in r["daily"]}
    assert days["2026-12-04"]["website_leads"] == 1 and days["2026-12-04"]["enrolled"] == 1
    assert days["2026-12-01"]["reach"] == (800 + 1500) * 9 // 10
    assert sum(p["website_leads"] for p in r["weekly"]) == 3 and all(p["reach"] is None for p in r["weekly"])
    assert len(r["monthly"]) == 1


def test_days_never_synced_are_missing_not_zero(client, db, graph, admin):
    backfill(graph, date(2026, 12, 10), date(2026, 12, 20))
    r = client.get(f"{META}/report", params={"date_from": "2026-12-05", "date_to": "2026-12-25"}).json()
    assert r["complete"] is False and r["coverage_from"] == "2026-12-10"
    days = {p["start"]: p for p in r["daily"]}
    assert days["2026-12-05"]["synced"] is False and days["2026-12-05"]["spend"] is None
    # Stored but no delivery (after the ads stopped): a real zero
    assert days["2026-12-20"]["synced"] is True and days["2026-12-20"]["spend"] > 0
    assert client.get(f"{META}/report", params={"date_from": "2026-12-21", "date_to": "2026-12-25"}).json()["totals"]["spend"] is None


def test_a_campaign_filter_and_its_ad_sets_and_ads(client, db, graph, admin, website_leads):
    backfill(graph)
    params = {"date_from": "2026-12-01", "date_to": "2026-12-20"}
    r = client.get(f"{META}/report", params={**params, "campaign": "120002"}).json()
    assert [c["id"] for c in r["campaigns"]] == ["120002"] and r["totals"]["website_leads"] == 0
    d = client.get(f"{META}/campaigns/120001", params=params).json()
    assert d["campaign"]["name"] == "PGDA January Intake"
    assert [(s["id"], s["name"], s["ads"]) for s in d["adsets"]] == [("230001", "Chennai 21-35", 1)]
    assert d["adsets"][0]["metrics"]["spend"] == round(sum(100.25 + i for i in range(20)), 2)
    # Website leads per ad set and ad only from the IDs in the link
    assert d["adsets"][0]["metrics"]["website_leads"] == 2 and d["ads"][0]["metrics"]["website_leads"] == 2
    assert d["ads"][0]["adset_name"] == "Chennai 21-35"
    assert client.get(f"{META}/campaigns/999", params=params).status_code == 404
    assert client.get(f"{META}/report", params={"date_from": "2026-12-10", "date_to": "2026-12-01"}).status_code == 422
    assert client.get(f"{META}/report", params={"campaign": "12x"}).status_code == 422


def test_a_website_campaign_can_be_linked_by_hand(client, db, graph, admin, website_leads):
    backfill(graph)
    s = client.get(f"{META}/settings").json()
    assert [u["utm_campaign"] for u in s["unlinked"]] == ["dec-mailer"]
    assert "meta_campaign_id={{campaign.id}}" in s["url_parameters"]
    linked = client.post(f"{META}/links", json={"utm_campaign": "dec-mailer", "campaign_id": "120002"})
    assert linked.status_code == 201 and linked.json()["unlinked"] == []
    assert client.post(f"{META}/links", json={"utm_campaign": "dec-mailer", "campaign_id": "120002"}).status_code == 409
    assert client.post(f"{META}/links", json={"utm_campaign": "other", "campaign_id": "555"}).status_code == 422
    r = client.get(f"{META}/report", params={"date_from": "2026-12-01", "date_to": "2026-12-20", "campaign": "120002"}).json()
    assert r["totals"]["website_leads"] == 1
    link_id = linked.json()["links"][0]["id"]
    assert client.delete(f"{META}/links/{link_id}").status_code == 200
    assert [a.action for a in db.scalars(select(AuditLog).order_by(AuditLog.id))][-2:] == ["meta.campaign_linked", "meta.campaign_unlinked"]


def test_the_pgda_enquiries_are_not_changed(client, db, graph, admin, website_leads):
    before = [(e.id, e.status, e.lead_status, e.utm_campaign, e.notify_status) for e in db.scalars(select(Enquiry).order_by(Enquiry.id))]
    backfill(graph)
    client.get(f"{META}/report")
    db.rollback()
    after = [(e.id, e.status, e.lead_status, e.utm_campaign, e.notify_status) for e in db.scalars(select(Enquiry).order_by(Enquiry.id))]
    assert after == before


# --- Exports and Sync Now ----------------------------------------------------------------------

def test_exports_keep_missing_figures_empty_and_are_audited(client, db, graph, admin, website_leads):
    backfill(graph)
    params = {"date_from": "2026-12-01", "date_to": "2026-12-20"}
    answer = client.get(f"{META}/report/export", params={**params, "format": "csv"})
    assert answer.status_code == 200 and "meta-ads-report-" in answer.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(answer.content.decode("utf-8-sig"))))
    awareness = next(r for r in rows if len(r) > 1 and r[1] == "PGDA Awareness")
    # Link clicks, CTR, CPC, Meta leads and Meta CPL: empty, not 0
    assert awareness[6:11] == ["", "", "", "", ""]
    xlsx = client.get(f"{META}/report/export", params={**params, "format": "xlsx"})
    names = zipfile.ZipFile(io.BytesIO(xlsx.content)).read("xl/workbook.xml").decode()
    for sheet in ("Summary", "By campaign", "By platform", "Website vs Meta leads", "Daily", "Weekly", "Monthly"):
        assert sheet in names
    exported = db.scalars(select(AuditLog).where(AuditLog.action == "meta.report_exported")).all()
    assert [e.changes["format"] for e in exported] == ["csv", "xlsx"]


def test_sync_now_runs_once_and_waits_between_requests(client, db, graph, admin):
    answer = client.post(f"{META}/sync")
    assert answer.status_code == 202
    run = db.get(MetaSyncRun, answer.json()["run_id"])
    db.refresh(run)
    assert run.kind == RunKind.MANUAL and run.status == RunStatus.SUCCEEDED and run.requested_by is not None
    assert (run.date_to - run.date_from).days == 6
    assert client.post(f"{META}/sync").status_code == 429
    assert client.get(f"{META}/status").json()["state"] == "connected"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "meta.sync_requested")) is not None
    settings_ = client.get(f"{META}/settings").json()
    assert settings_["runs"][0]["requested_by"] == "Test User"


def test_publishers_read_figures_but_cannot_sync(client, make_user, login, graph):
    make_user("publisher")
    login()
    assert client.get(f"{META}/report").status_code == 200
    assert client.get(f"{META}/settings").status_code == 403
    assert client.post(f"{META}/sync").status_code == 403


def test_campaign_figures_against_the_fixture_by_hand(db, graph):
    """The sums the report shows, worked out from the fixture independently."""
    backfill(graph)
    r = reports.report(db, *DECEMBER)
    jan = next(c for c in r.campaigns if c.id == "120001").metrics
    expected_spend = sum(Decimal(fx.day_figures("120001", DECEMBER[0] + timedelta(days=i))["spend"]) for i in range(20))
    assert Decimal(str(jan.spend)) == expected_spend
    assert jan.impressions == sum(int(fx.day_figures("120001", DECEMBER[0] + timedelta(days=i))["impressions"]) for i in range(20))
    assert jan.meta_cpl == round(float(expected_spend / 40), 2)

# --- Meta details entered in the CMS -----------------------------------------------------------

KEY = "a-credentials-key-for-tests-only-0123456789"
DETAILS = {"ad_account_id": f"act_{fx.ACCOUNT}", "access_token": fx.TOKEN, "app_id": fx.APP_ID, "app_secret": fx.APP_SECRET}


@pytest.fixture
def stand_in(monkeypatch):
    """The stand-in for Meta, with nothing in the settings file: details come from the CMS."""
    monkeypatch.setattr(settings, "CREDENTIALS_KEY", SecretStr(KEY))
    fake = fx.FakeGraph()

    def client(**options):
        return MetaClient(transport=fake, sleep=lambda s: None, **options)

    fake.client = client
    monkeypatch.setattr(sync, "MetaClient", lambda **o: client(**o))
    monkeypatch.setattr("app.modules.meta_ads.router.MetaClient", lambda **o: client(**o))
    return fake


def test_details_entered_in_the_cms_are_checked_stored_encrypted_and_never_returned(client, db, stand_in, admin):
    before = client.get(f"{META}/credentials").json()
    assert (before["source"], before["can_save"]) == (None, True)
    answer = client.put(f"{META}/credentials", json=DETAILS)
    assert answer.status_code == 200, answer.text
    saved = answer.json()
    assert (saved["source"], saved["ad_account_id"], saved["app_id"], saved["token_hint"], saved["app_secret_set"]) == ("cms", "act_111", fx.APP_ID, fx.TOKEN[-4:], True)
    assert saved["updated_by"] == "Test User"
    for text in (answer.text, client.get(f"{META}/credentials").text, client.get(f"{META}/status").text, client.get(f"{META}/settings").text):
        assert fx.TOKEN not in text and fx.APP_SECRET not in text
    db.rollback()
    row = db.get(MetaCredentials, 1)
    assert fx.TOKEN not in row.token_encrypted and fx.APP_SECRET not in row.app_secret_encrypted
    assert credentials.decrypt(row.token_encrypted) == fx.TOKEN
    # The audit log says what changed, never the values
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "meta.credentials_saved"))
    assert entry.changes["token_changed"] is True and fx.TOKEN not in json.dumps(entry.changes) and fx.APP_SECRET not in json.dumps(entry.changes)
    # The sync uses them
    status = client.get(f"{META}/status").json()
    assert status["configured"] is True and status["state"] == "never_synced"
    run = sync.sync(RunKind.BACKFILL, *DECEMBER)
    assert run.status == RunStatus.SUCCEEDED and count(db, MetaCampaign) == 2


def test_wrong_details_are_not_saved(client, db, stand_in, admin):
    answer = client.put(f"{META}/credentials", json={**DETAILS, "access_token": "EAAnot-the-right-token-1234"})
    assert answer.status_code == 422 and "nothing was saved" in answer.json()["detail"]
    assert "EAAnot-the-right-token-1234" not in answer.text
    assert client.put(f"{META}/credentials", json={**DETAILS, "ad_account_id": "act_222"}).status_code == 422
    assert count(db, MetaCredentials) == 0
    assert client.get(f"{META}/status").json()["configured"] is False


def test_a_badly_pasted_token_is_refused_without_being_echoed(client, stand_in, admin):
    pasted = "EAAB token with spaces 0123456789"
    answer = client.put(f"{META}/credentials", json={**DETAILS, "access_token": pasted})
    assert answer.status_code == 422 and pasted not in answer.text
    assert client.put(f"{META}/credentials", json={**DETAILS, "ad_account_id": "12ab"}).status_code == 422
    assert client.put(f"{META}/credentials", json={**DETAILS, "access_token": ""}).json()["detail"] == "Enter the access token"


def test_a_token_that_can_change_ads_is_refused(client, db, stand_in, admin):
    stand_in.scopes = ["ads_read", "ads_management"]
    answer = client.put(f"{META}/credentials", json=DETAILS)
    assert answer.status_code == 422 and "ads_read only" in answer.json()["detail"]
    assert count(db, MetaCredentials) == 0


def test_an_empty_token_keeps_the_saved_one_and_disconnecting_removes_it(client, db, stand_in, admin):
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    kept = client.put(f"{META}/credentials", json={**DETAILS, "access_token": "", "app_secret": ""})
    assert kept.status_code == 200 and kept.json()["token_hint"] == fx.TOKEN[-4:]
    # Without an app, no secret is kept
    no_app = client.put(f"{META}/credentials", json={"ad_account_id": "act_111", "access_token": "", "app_id": "", "app_secret": ""}).json()
    assert (no_app["app_id"], no_app["app_secret_set"]) == ("", False)
    gone = client.delete(f"{META}/credentials")
    assert gone.status_code == 200 and gone.json()["source"] is None
    assert client.get(f"{META}/status").json()["state"] == "not_configured"
    assert count(db, AuditLog, AuditLog.action == "meta.credentials_removed") == 1


def test_another_key_makes_saved_details_unreadable(client, stand_in, admin, monkeypatch):
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    monkeypatch.setattr(settings, "CREDENTIALS_KEY", SecretStr("another-key-for-tests-only-9876543210xyz"))
    saved = client.get(f"{META}/credentials").json()
    assert (saved["source"], saved["unreadable"]) == (None, True)
    status = client.get(f"{META}/status").json()
    assert status["configured"] is False and any("can no longer be read" in w for w in status["warnings"])


def test_without_a_key_nothing_can_be_saved(client, stand_in, admin, monkeypatch):
    monkeypatch.setattr(settings, "CREDENTIALS_KEY", SecretStr(""))
    assert client.get(f"{META}/credentials").json()["can_save"] is False
    answer = client.put(f"{META}/credentials", json=DETAILS)
    assert answer.status_code == 409 and "CREDENTIALS_KEY" in answer.json()["detail"]


def test_the_settings_file_wins_and_cannot_be_changed_here(client, graph, admin):
    saved = client.get(f"{META}/credentials").json()
    assert (saved["source"], saved["ad_account_id"], saved["token_hint"]) == ("server", "act_111", "")
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 409


def test_only_admins_see_or_change_the_meta_details(client, make_user, login, stand_in):
    make_user("publisher")
    login()
    assert client.get(f"{META}/credentials").status_code == 403
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 403
    assert client.delete(f"{META}/credentials").status_code == 403

def test_wrong_details_never_replace_working_ones(client, db, stand_in, admin):
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    db.rollback()
    before = (db.get(MetaCredentials, 1).token_encrypted, db.get(MetaCredentials, 1).updated_at)
    for wrong in ({**DETAILS, "access_token": "EAAwrong-token-0123456789"}, {**DETAILS, "ad_account_id": "act_999"}, {**DETAILS, "app_secret": "a-wrong-app-secret-123"}):
        assert client.put(f"{META}/credentials", json=wrong).status_code == 422
    db.rollback()
    row = db.get(MetaCredentials, 1)
    assert (row.token_encrypted, row.updated_at) == before and credentials.decrypt(row.token_encrypted) == fx.TOKEN
    assert client.get(f"{META}/status").json()["configured"] is True


def test_an_expired_cms_token_asks_for_a_new_one_and_a_new_token_reconnects(client, db, stand_in, admin):
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    assert sync.sync(RunKind.BACKFILL, *DECEMBER).status == RunStatus.SUCCEEDED
    stand_in.token = "a-newer-token-made-in-business-settings-42"
    assert sync.sync(RunKind.BACKFILL, *DECEMBER).status == RunStatus.FAILED
    status = client.get(f"{META}/status").json()
    assert status["state"] == "needs_reconnecting" and "Integration Settings" in status["last_error"]
    assert client.put(f"{META}/credentials", json={**DETAILS, "access_token": stand_in.token}).status_code == 200
    assert sync.sync(RunKind.BACKFILL, *DECEMBER).status == RunStatus.SUCCEEDED
    assert client.get(f"{META}/status").json()["state"] == "connected"


def test_switching_ad_account_in_the_cms_does_not_mix_figures(client, db, stand_in, admin):
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    sync.sync(RunKind.BACKFILL, *DECEMBER)
    stand_in.account = "222"
    assert client.put(f"{META}/credentials", json={**DETAILS, "ad_account_id": "act_222", "access_token": ""}).status_code == 200
    assert any("another ad account" in w for w in client.get(f"{META}/status").json()["warnings"])
    sync.sync(RunKind.BACKFILL, date(2026, 12, 1), date(2026, 12, 2))
    assert [a.account_id for a in db.scalars(select(MetaAccount))] == ["222"]
    assert count(db, MetaInsight, MetaInsight.day > date(2026, 12, 2)) == 0


def test_the_scheduled_sync_uses_the_cms_details_and_stops_after_disconnecting(client, db, stand_in, admin, capsys, monkeypatch):
    from scripts import meta_sync

    monkeypatch.setattr(meta_sync, "MetaClient", stand_in.client)  # never the real Meta
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    monkeypatch.setattr("sys.argv", ["meta_sync", "--since", "2026-12-01", "--until", "2026-12-05"])
    assert meta_sync.main() == 0
    assert "succeeded" in capsys.readouterr().out and count(db, MetaCampaign) == 2
    monkeypatch.setattr("sys.argv", ["meta_sync", "--check"])
    assert meta_sync.main() == 0
    out = capsys.readouterr().out
    assert "with the details in the CMS" in out and fx.TOKEN not in out
    assert client.delete(f"{META}/credentials").status_code == 200
    calls = len(stand_in.requests)
    monkeypatch.setattr("sys.argv", ["meta_sync"])
    assert meta_sync.main() == 0
    assert "not set up" in capsys.readouterr().out and len(stand_in.requests) == calls
    # Figures copied before disconnecting stay
    assert count(db, MetaInsight) > 0


def test_tokens_never_reach_the_logs(client, db, stand_in, admin, caplog):
    caplog.set_level(logging.DEBUG)
    client.put(f"{META}/credentials", json={**DETAILS, "access_token": "EAAwrong-token-0123456789"})
    assert client.put(f"{META}/credentials", json=DETAILS).status_code == 200
    stand_in.token = "rotated"
    sync.sync(RunKind.BACKFILL, *DECEMBER)
    logged = caplog.text + " ".join(r.message for r in db.scalars(select(MetaSyncRun)))
    for secret in (fx.TOKEN, fx.APP_SECRET, "EAAwrong-token-0123456789"):
        assert secret not in logged
