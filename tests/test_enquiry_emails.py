"""The email to staff about each new enquiry: its contents, recipients per form, delivery
tracking, retries, and that it is never sent twice."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.modules.auth.service import utc_now
from app.modules.enquiries import notify
from app.modules.enquiries.model import Enquiry
from scripts import retry_notifications
from tests.test_contact_enquiries import PERSON as CONTACT
from tests.test_enquiries import PERSON as PGDA
from tests.test_job_submissions import send as send_job


pytestmark = pytest.mark.usefixtures("media_root")


class Outbox(list):
    """Stands in for the mail server; `refuse` makes the next sends fail."""

    refuse = False


@pytest.fixture
def outbox(monkeypatch):
    sent = Outbox()

    class FakeSmtp:
        ssl = False

        def __init__(self, host, port, timeout, context=None):
            if sent.refuse:
                raise ConnectionRefusedError("[Errno 111] Connection refused by smtp.example.org")
            self.mail = {"host": host, "port": port, "ssl": self.ssl, "tls": False, "context": context}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            self.mail["tls"], self.mail["context"] = True, context

        def login(self, user, password):
            self.mail["login"] = (user, password)

        def send_message(self, message):
            sent.append({**self.mail, "message": message})

    class FakeSmtpSsl(FakeSmtp):
        ssl = True

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(notify.smtplib, "SMTP_SSL", FakeSmtpSsl)
    return sent


@pytest.fixture
def mail_on(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(settings, "SMTP_PORT", 2525)
    monkeypatch.setattr(settings, "SMTP_FROM", "website@example.org")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "website")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS", "office@example.org")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_ALLOWED_DOMAINS", "example.org")


def rows(db) -> list[Enquiry]:
    db.rollback()
    db.expire_all()
    return list(db.scalars(select(Enquiry).order_by(Enquiry.id)))


def text_of(message) -> str:
    """The plain-text part, which also serves clients that do not show HTML."""
    return message.get_body(("plain",)).get_content()


def contact(client, **changes):
    return client.post("/api/v1/enquiries/contact", json={**CONTACT, **changes})


def age(db, minutes=5):
    """Makes every enquiry older, as the retry waits for new ones' own attempt."""
    db.execute(update(Enquiry).values(created_at=utc_now() - timedelta(minutes=minutes)))
    db.commit()


def test_contact_email_carries_the_details(client, db, outbox, mail_on):
    assert contact(client).status_code == 201
    [mail] = outbox
    assert (mail["host"], mail["port"], mail["tls"], mail["ssl"], mail["login"][0]) == ("smtp.example.org", 2525, True, False, "website")
    message = mail["message"]
    assert message["To"] == "office@example.org"
    assert message["From"] == "Ad Club Madras <website@example.org>"
    assert message["Subject"] == "New Contact form message: Ravi Kumar"
    assert message["Reply-To"] == "Ravi Kumar <ravi@example.com>"
    text = text_of(message)
    for detail in ("Name: Ravi Kumar", "Company: Kumar & Co", "Email: ravi@example.com", "Phone: 04442694778",
                   "We would like to sponsor the next event.", "IST"):
        assert detail in text
    # The email carries everything; it does not send staff to the CMS.
    assert "/admin" not in text
    [row] = rows(db)
    assert (row.notify_status, row.notify_attempts, row.notify_error) == ("sent", 1, "")
    assert row.notify_attempted_at is not None


def test_each_form_has_its_own_recipients(client, db, outbox, mail_on, monkeypatch):
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS_PGDA", "pgda@example.org, dean@example.org")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS_JOB", "careers@example.org")
    assert client.post("/api/v1/enquiries/pgda", json=PGDA).status_code == 201
    assert send_job(client).status_code == 201
    assert contact(client, email="other@example.com").status_code == 201  # no list of its own
    pgda, job, message = (mail["message"] for mail in outbox)

    assert pgda["To"] == "pgda@example.org, dean@example.org"
    assert pgda["Subject"] == "New PGDA course enquiry: Meena Rajan"
    assert "Profile: Working professional" in text_of(pgda)
    assert text_of(pgda).startswith("A new PGDA course enquiry arrived")
    assert text_of(message).startswith("A new contact form message arrived")

    assert job["To"] == "careers@example.org"
    assert job["Subject"] == "New Job submission: Sample Agency"
    text = text_of(job)
    for detail in ("Company: Sample Agency", "Job title: Art Director", "Email: hr@agency.example.com",
                   "Location: Chennai", "Lead campaigns.", "Nothing is published"):
        assert detail in text

    assert message["To"] == "office@example.org"


def test_a_job_still_waits_for_approval(client, db, outbox, mail_on):
    assert send_job(client).status_code == 201
    [row] = rows(db)
    assert (row.status, row.job_key, row.notify_status) == ("new", None, "sent")


def test_mail_failure_is_recorded_and_retried_once(client, db, outbox, mail_on):
    outbox.refuse = True
    assert contact(client).status_code == 201
    [row] = rows(db)
    assert (row.status, row.notify_status, row.notify_attempts) == ("new", "failed", 1)
    assert row.notify_error == "Could not reach the mail server."
    assert outbox == []

    outbox.refuse = False
    age(db)
    assert notify.due(db, utc_now()) == [row.id]
    assert notify.send(row.id) == "sent"
    assert len(outbox) == 1
    [row] = rows(db)
    assert (row.notify_status, row.notify_attempts, row.notify_error) == ("sent", 2, "")

    # Nothing is due any more, and a second try sends nothing.
    assert notify.due(db, utc_now()) == []
    assert notify.send(row.id) is None
    assert len(outbox) == 1


def test_attempts_stop_after_the_limit(client, db, outbox, mail_on):
    outbox.refuse = True
    contact(client)
    age(db)
    [row] = rows(db)
    for _ in range(notify.MAX_ATTEMPTS + 2):
        notify.send(row.id)
    [row] = rows(db)
    assert (row.notify_status, row.notify_attempts) == ("failed", notify.MAX_ATTEMPTS)
    assert notify.due(db, utc_now()) == []


def test_an_interrupted_attempt_is_tried_again(client, db, outbox, mail_on):
    outbox.refuse = True
    contact(client)
    [row] = rows(db)
    long_ago = utc_now() - timedelta(hours=1)
    db.execute(update(Enquiry).values(notify_status="sending", notify_attempted_at=long_ago, created_at=long_ago))
    db.commit()
    outbox.refuse = False
    assert notify.due(db, utc_now()) == [row.id]
    assert notify.send(row.id) == "sent" and len(outbox) == 1


def test_an_attempt_in_progress_is_not_doubled(client, db, outbox, mail_on):
    outbox.refuse = True
    contact(client)
    [row] = rows(db)
    db.execute(update(Enquiry).values(notify_status="sending", notify_attempted_at=utc_now()))
    db.commit()
    outbox.refuse = False
    assert notify.send(row.id) is None
    assert notify.due(db, utc_now()) == []
    assert outbox == []


def test_sent_twice_is_emailed_once(client, db, outbox, mail_on):
    assert [contact(client).status_code for _ in range(3)] == [201] * 3
    assert len(rows(db)) == 1 and len(outbox) == 1


def test_without_mail_nothing_is_sent_and_that_is_recorded(client, db, outbox):
    assert contact(client).status_code == 201
    [row] = rows(db)
    assert (row.notify_status, row.notify_attempts) == ("off", 0)
    assert outbox == [] and notify.due(db, utc_now()) == []


def test_spam_is_not_emailed(client, db, outbox, mail_on):
    contact(client, website="https://x.example")
    [row] = rows(db)
    assert (row.status, row.notify_status) == ("spam", None)
    assert outbox == []


def test_ssl_port(client, db, outbox, mail_on, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_SSL", True)
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    contact(client)
    [mail] = outbox
    assert (mail["port"], mail["ssl"], mail["tls"]) == (465, True, False)


def test_header_injection_is_impossible(db, mail_on):
    row = Enquiry(id=7, source="contact", status="new", name="Ravi\r\nBcc: x@evil.example", email="r@example.com",
                  mobile="1", profile="", company="", message="Hello", note="", created_at=utc_now())
    message = notify.compose(row)
    assert "\n" not in message["Subject"] and "Bcc" not in message.keys()


def test_staff_see_how_the_email_went(client, db, outbox, mail_on, make_user, login):
    outbox.refuse = True
    contact(client)
    make_user("publisher", email="publisher@example.com")
    assert login("publisher@example.com").status_code == 200
    [item] = client.get("/api/v1/admin/enquiries").json()["items"]
    assert item["notify_status"] == "failed"
    assert item["notify_error"]
    assert item["notify_attempted_at"]


def test_retry_command(client, db, outbox, mail_on, capsys, monkeypatch):
    outbox.refuse = True
    contact(client)
    age(db)
    outbox.refuse = False
    monkeypatch.setattr("sys.argv", ["retry_notifications", "--list"])
    assert retry_notifications.main() == 0
    assert "Due:" in capsys.readouterr().out and outbox == []
    monkeypatch.setattr("sys.argv", ["retry_notifications"])
    assert retry_notifications.main() == 0
    out = capsys.readouterr().out
    assert ": sent" in out and "Ravi" not in out
    assert len(outbox) == 1


def test_retry_command_runs_on_its_own():
    """The retry runs in its own process, without the API's imports: every table it refers to
    must still be known, or saving the outcome fails after the email has gone."""
    import subprocess
    import sys

    code = (
        "import scripts.retry_notifications\n"
        "from app.modules.enquiries.model import Enquiry\n"
        "print(sorted(fk.column.table.name for fk in Enquiry.__table__.foreign_keys))\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-500:]
    assert "media_assets" in done.stdout and "users" in done.stdout


# --- Safety of the mail settings -------------------------------------------------------------

def make_settings(**changes):
    from app.core.config import Settings

    base = {"DB_USER": "u", "DB_PASSWORD": "p", "DB_NAME": "n", "APP_ENV": "development",
            "SMTP_HOST": "smtp.example.org", "SMTP_FROM": "website@example.org",
            "ENQUIRY_NOTIFY_EMAILS": "office@example.org", "ENQUIRY_NOTIFY_ALLOWED_DOMAINS": "example.org"}
    return Settings(_env_file=None, **{**base, **changes})


def test_safe_mail_settings_are_accepted():
    assert make_settings().smtp_problem() is None
    assert make_settings(ENQUIRY_NOTIFY_ALLOWED_DOMAINS="Example.org, @club.example").smtp_problem() is None
    # A relay on this machine may skip TLS, outside production only.
    assert make_settings(SMTP_HOST="127.0.0.1", SMTP_STARTTLS=False).smtp_problem() is None
    # No mail server, or nobody to tell: nothing to check.
    assert make_settings(SMTP_HOST="", ENQUIRY_NOTIFY_ALLOWED_DOMAINS="").smtp_problem() is None


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"ENQUIRY_NOTIFY_ALLOWED_DOMAINS": ""}, "Set ENQUIRY_NOTIFY_ALLOWED_DOMAINS"),
        ({"ENQUIRY_NOTIFY_EMAILS_PGDA": "someone@gmail.com"}, "ENQUIRY_NOTIFY_EMAILS_PGDA: someone@gmail.com is not at an approved domain"),
        ({"ENQUIRY_NOTIFY_EMAILS": "office@example.org.evil.example"}, "not at an approved domain"),
        ({"ENQUIRY_NOTIFY_EMAILS_JOB": "no-at-sign"}, "not valid"),
        ({"ENQUIRY_NOTIFY_EMAILS": "A <office@example.org>"}, "not valid"),
        ({"SMTP_STARTTLS": False}, "needs TLS"),
        ({"SMTP_HOST": "127.0.0.1", "SMTP_STARTTLS": False, "APP_ENV": "production"}, "needs TLS"),
    ],
)
def test_unsafe_mail_settings_stop_the_api(changes, problem):
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match=problem):
        make_settings(**changes)


def test_an_unapproved_recipient_is_never_sent_to(client, db, outbox, mail_on, monkeypatch):
    """Settings changed while running cannot get round the check made at start-up."""
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS_CONTACT", "someone@gmail.com")
    assert contact(client).status_code == 201
    [row] = rows(db)
    assert (row.status, row.notify_status) == ("new", "off")
    assert outbox == []


def test_without_tls_nothing_is_sent(client, db, outbox, mail_on, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_STARTTLS", False)
    contact(client)
    assert rows(db)[0].notify_status == "off" and outbox == []


def test_the_certificate_is_verified(client, db, outbox, mail_on, monkeypatch):
    import ssl

    contact(client)
    monkeypatch.setattr(settings, "SMTP_SSL", True)
    contact(client, email="other@example.com")
    for mail in outbox:
        context = mail["context"]
        assert isinstance(context, ssl.SSLContext)
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (lambda s: s.SMTPAuthenticationError(535, b"5.7.8 Username website@club.example and Password p4ss not accepted"),
         "The mail server refused the sign-in (code 535). Check SMTP_USERNAME and SMTP_PASSWORD."),
        (lambda s: s.SMTPRecipientsRefused({"office@example.org": (550, b"no such user office@example.org")}),
         "The mail server refused the recipients."),
        (lambda s: s.SMTPSenderRefused(553, b"website@example.org not owned by user", "website@example.org"),
         "The mail server refused the sender address (code 553). Check SMTP_FROM."),
        (lambda s: s.SMTPNotSupportedError("STARTTLS extension not supported by server."),
         "The mail server does not offer TLS, so nothing was sent."),
        (lambda s: __import__("ssl").SSLCertVerificationError(1, "hostname 'smtp.internal.example' doesn't match"),
         "The secure connection to the mail server failed (certificate or TLS)."),
        (lambda s: TimeoutError("timed out connecting to 10.0.0.5:587"), "The mail server did not answer in time."),
        (lambda s: OSError("getaddrinfo failed for smtp.internal.example"), "Could not reach the mail server."),
    ],
)
def test_errors_never_repeat_the_mail_servers_words(client, db, mail_on, monkeypatch, caplog, error, text):
    import smtplib

    def fail(*args, **kwargs):
        raise error(smtplib)

    monkeypatch.setattr(notify.smtplib, "SMTP", fail)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", __import__("pydantic").SecretStr("p4ss"))
    contact(client)
    [row] = rows(db)
    assert (row.notify_status, row.notify_error) == ("failed", text)
    logged = caplog.text
    for secret in ("p4ss", "website@club.example", "no such user", "smtp.internal.example", "10.0.0.5", "Ravi", "ravi@example.com"):
        assert secret not in row.notify_error and secret not in logged


def test_recovery_after_a_crash_mid_send(client, db, outbox, mail_on):
    """The process stops after claiming an enquiry and before saving the outcome: the claim
    blocks a second send until it is stale, then one retry sends it."""
    outbox.refuse = True
    contact(client)
    [row] = rows(db)
    db.execute(update(Enquiry).values(notify_status="sending", notify_attempted_at=utc_now() - timedelta(minutes=5),
                                      created_at=utc_now() - timedelta(minutes=30)))
    db.commit()
    outbox.refuse = False
    assert notify.due(db, utc_now()) == [] and notify.send(row.id) is None  # 5 minutes: still in progress
    later = utc_now() + timedelta(minutes=11)
    assert notify.due(db, later) == [row.id]
    assert rows(db)[0].notify_error == "The attempt was interrupted"
    assert [notify.send(row.id), notify.send(row.id)] == ["sent", None]
    assert len(outbox) == 1


def test_parallel_sends_deliver_once(client, db, outbox, mail_on, monkeypatch):
    """Two workers pick up the same enquiry at the same moment: one sends, the other finds it
    already claimed."""
    import threading

    outbox.refuse = True
    contact(client)
    [row] = rows(db)
    outbox.refuse = False
    db.execute(update(Enquiry).values(notify_status="failed"))
    db.commit()
    start = threading.Barrier(4)
    results = []

    def worker():
        start.wait()
        results.append(notify.send(row.id))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(map(str, results)) == ["None", "None", "None", "sent"]
    assert len(outbox) == 1


def test_a_settings_error_does_not_print_the_passwords():
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as caught:
        make_settings(ENQUIRY_NOTIFY_EMAILS="someone@gmail.com", SMTP_PASSWORD="TopSecretValue123", DB_PASSWORD="DbSecret456")
    text = str(caught.value)
    assert "not at an approved domain" in text
    assert "TopSecretValue123" not in text and "DbSecret456" not in text


def test_sender_name(client, db, outbox, mail_on, monkeypatch):
    """The club's name is shown, whatever name SMTP_FROM itself carries; the address is kept."""
    monkeypatch.setattr(settings, "SMTP_FROM", "Other Company <website@example.org>")
    contact(client)
    monkeypatch.setattr(settings, "SMTP_FROM_NAME", "")
    contact(client, email="other@example.com")
    assert [mail["message"]["From"] for mail in outbox] == ["Ad Club Madras <website@example.org>", "website@example.org"]

# --- The branded HTML version -------------------------------------------------------------

def html_of(message) -> str:
    return message.get_body(("html",)).get_content()


def parts(message) -> list[str]:
    return [part.get_content_type() for part in message.iter_parts()]


def test_each_email_has_a_plain_text_and_an_html_version(client, db, outbox, mail_on):
    assert contact(client).status_code == 201
    assert client.post("/api/v1/enquiries/pgda", json=PGDA).status_code == 201
    assert send_job(client).status_code == 201
    for mail in outbox:
        message = mail["message"]
        assert message.get_content_type() == "multipart/alternative"
        # Clients show the last part they can: the HTML one, with the text one as the fallback.
        assert parts(message) == ["text/plain", "multipart/related"]
        html_part, logo = message.get_payload()[1].iter_parts()
        assert html_part.get_content_type() == "text/html"
        # The logo travels inside the email, shown by its Content-ID.
        assert (logo.get_content_type(), logo["Content-ID"]) == ("image/png", "<adclub-logo@adclubmadras.com>")
        assert logo.get_content_disposition() == "inline"
        assert logo.get_content() == (Path(notify.__file__).parent / "email_templates" / "adclub-logo.png").read_bytes()
        assert logo.get_content()[:8] == b"\x89PNG\r\n\x1a\n"
        assert text_of(message).startswith("A new ")
    assert len(outbox) == 3


def test_contact_html_shows_the_submitted_details(client, db, outbox, mail_on):
    assert contact(client).status_code == 201
    [row] = rows(db)
    html = html_of(outbox[0]["message"])
    for detail in ("New contact form message", "Ravi Kumar", "Kumar &amp; Co", "ravi@example.com", "04442694778",
                   "We would like to sponsor the next event.", f"#{row.id}", "IST",
                   'src="cid:adclub-logo@adclubmadras.com"', "#FEC902", "#0F6546", "#FBEDCE"):
        assert detail in html, detail
    assert "/admin" not in html and "CMS" not in html
    assert "Pending approval" not in html


def test_pgda_html_shows_the_profile(client, db, outbox, mail_on):
    assert client.post("/api/v1/enquiries/pgda", json=PGDA).status_code == 201
    html = html_of(outbox[0]["message"])
    for detail in ("New PGDA course enquiry", "Meena Rajan", "Working professional"):
        assert detail in html, detail
    assert "Pending approval" not in html


def test_careers_html_is_pending_approval_and_hides_the_logo_file(client, db, outbox, mail_on):
    from app.modules.media.model import MediaAsset

    assert send_job(client).status_code == 201
    message = outbox[0]["message"]
    html = html_of(message)
    [row] = rows(db)
    for detail in ("New job submission", "Sample Agency", "Art Director", "hr@agency.example.com", row.mobile,
                   "Full Time", "Chennai", "jobs@agency.example.com", "https://agency.example.com",
                   "Lead campaigns.<br>\nThree years of experience.", "Pending approval"):
        assert detail in html, detail
    assert "Status: Pending approval" in text_of(message)
    db.rollback()
    [logo] = db.scalars(select(MediaAsset)).all()
    assert not logo.is_public
    for private in (logo.public_id, logo.original_name, "/media/", "/uploads/"):
        assert private not in html and private not in text_of(message)
    # The only picture is the club's own logo.
    assert html.count("<img ") == 1


def stored(**values) -> Enquiry:
    """An enquiry as it could be stored, without the checks the forms make first."""
    from datetime import datetime

    base = dict(id=7, source="contact", status="new", name="Ravi Kumar", company="", email="ravi@example.com",
                mobile="04442694778", profile="", message="", created_at=datetime(2026, 12, 22, 9, 10, 40))
    return Enquiry(**{**base, **values})


def test_html_escapes_what_visitors_type(mail_on):
    # The forms refuse some of these characters; the email escapes them all the same.
    message = notify.compose(stored(name='Ravi <b>"Kumar"</b>', company="Kumar & Co <script>alert(1)</script>",
                                    message="Hello <img src=x onerror=alert(1)>\nLine two & more — தமிழ் ₹"))
    html = html_of(message)
    assert "<script" not in html and "<img src=x" not in html and "<b>" not in html
    for escaped in ("Ravi &lt;b&gt;&quot;Kumar&quot;&lt;/b&gt;", "Kumar &amp; Co &lt;script&gt;alert(1)&lt;/script&gt;",
                    "Hello &lt;img src=x onerror=alert(1)&gt;<br>\nLine two &amp; more — தமிழ் ₹"):
        assert escaped in html, escaped
    # The subject is still the plain value.
    assert message["Subject"] == 'New Contact form message: Ravi <b>"Kumar"</b>'


def test_html_is_built_for_email_clients(client, db, outbox, mail_on):
    assert contact(client).status_code == 201
    assert send_job(client).status_code == 201
    for mail in outbox:
        html = html_of(mail["message"])
        lowered = html.lower()
        for banned in ("<script", "<link", "@import", "@font-face", "fonts.googleapis", "display:flex", "display: grid",
                       "position:", "<div class=", "javascript:"):
            assert banned not in lowered, banned
        assert html.startswith("<!DOCTYPE html>")
        assert 'width="600"' in html and "max-width:600px" in html  # 600px, and a fixed width for Outlook
        assert "<!--[if mso]>" in html  # Outlook's own table and fonts
        assert "@media only screen and (max-width: 620px)" in html  # stacks on phones
        assert html.count("<table") == html.count('role="presentation"')
        assert 'alt="Advertising Club Madras"' in html


def test_the_html_loads_nothing_from_a_website(mail_on):
    for source in ("contact", "pgda", "job"):
        html = html_of(notify.compose(stored(source=source, company="Agency", profile="Writer")))
        assert "localhost" not in html and "src=\"http" not in html and "url(" not in html
        assert [src for src in re.findall(r'src="([^"]*)"', html)] == ["cid:adclub-logo@adclubmadras.com"]


def test_an_old_job_message_in_another_shape_is_shown_whole():
    content = notify.content_of(stored(source="job", name="Agency", company="Agency", email="hr@agency.example.com",
                                       mobile="", profile="Writer", message="Free text\nwith: a colon"))
    assert content.message == "Free text\nwith: a colon"
    assert [label for label, _ in content.fields] == ["Company", "Job title", "Email"]
