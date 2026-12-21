from app.core.security_headers import SECURITY_HEADERS


def test_every_answer_carries_the_security_headers(client):
    answers = [
        client.get("/api/v1/content/homepage"),  # public content, found or not
        client.get("/api/v1/admin/users"),  # refused: no session
        client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example", "Cookie": "adclub_session=x"}),  # cross-site
        client.get("/api/v1/media/0123456789abcdef0123456789abcdef/web"),  # unknown file
    ]
    assert [a.status_code for a in answers][1:] == [401, 403, 404]
    for answer in answers:
        for name, value in SECURITY_HEADERS.items():
            assert answer.headers[name] == value
