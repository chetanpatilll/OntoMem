"""Security and privacy regressions: review-queue privacy, erasure, reviewer role, rate limits, evaluation jobs."""

import pytest
from fastapi.testclient import TestClient

from ontomem.backend.app import create_app
from ontomem.backend.state import AppState


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    app = create_app(str(tmp_path_factory.mktemp("sec")), seed_demo=True)
    with TestClient(app) as c:
        yield c


def auth(client, username, password="secret123"):
    r = client.post("/api/auth/register", json={"username": username, "password": password})
    if r.status_code == 409:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def surfaces(client, h):
    return {p["surface"] for p in client.get("/api/ontology/proposals", headers=h).json()}


def test_review_queue_is_private(client):
    """Regression: anyone, without logging in, could read phrases other users had typed."""
    a, b = auth(client, "sec_a"), auth(client, "sec_b")
    client.post("/api/chat", json={"text": "I really love ayahuasca retreats."}, headers=a)
    assert client.get("/api/ontology/proposals").status_code == 401
    assert "ayahuasca retreats" in surfaces(client, a)  # your own phrase
    assert "ayahuasca retreats" not in surfaces(client, b)  # not someone else's
    demo = client.post("/api/auth/login", json={"username": "asha", "password": "demo1234"}).json()
    assert demo["account"]["is_admin"]  # demo reviewer sees the whole queue
    assert "ayahuasca retreats" in surfaces(client, {"Authorization": f"Bearer {demo['token']}"})


def test_erase_removes_phrases_from_the_review_queue(client):
    """Regression: after DELETE /api/me/data the user's phrases stayed in the review queue."""
    a, b = auth(client, "sec_c"), auth(client, "sec_d")
    client.post("/api/chat", json={"text": "I love yerba mate."}, headers=a)  # only sec_c says this
    client.post("/api/chat", json={"text": "I love kvass."}, headers=a)  # both say this
    client.post("/api/chat", json={"text": "I love kvass."}, headers=b)
    admin = client.post("/api/auth/login", json={"username": "asha", "password": "demo1234"}).json()["token"]
    ah = {"Authorization": f"Bearer {admin}"}
    before = {p["surface"]: p["occurrences"] for p in client.get("/api/ontology/proposals", headers=ah).json()}
    assert before.get("yerba mate") == 1 and before.get("kvass") == 2
    r = client.delete("/api/me/data", headers=a).json()
    assert r["review_items_removed"] == 1
    after = {p["surface"]: p["occurrences"] for p in client.get("/api/ontology/proposals", headers=ah).json()}
    assert "yerba mate" not in after and after["kvass"] == 1
    assert "kvass" in surfaces(client, b)


def test_only_reviewers_change_the_shared_ontology(client):
    h = auth(client, "sec_e")
    client.post("/api/chat", json={"text": "I love horchata."}, headers=h)
    pid = next(p["id"] for p in client.get("/api/ontology/proposals", headers=h).json() if p["surface"] == "horchata")
    assert client.post(f"/api/ontology/proposals/{pid}", json={"approve": False}, headers=h).status_code == 403
    assert client.post("/api/ontology/proposals/refresh", headers=h).status_code == 403
    assert not client.get("/api/auth/me", headers=h).json()["is_admin"]


def test_token_in_url_is_not_accepted_and_stream_uses_post(client):
    h = auth(client, "sec_f")
    token = h["Authorization"].split()[1]
    assert client.get("/api/memory", params={"token": token}).status_code == 401
    with client.stream("POST", "/api/chat/stream", json={"text": "I love jazz."}, headers=h) as r:
        body = "".join(r.iter_text())
    assert r.status_code == 200 and "event: done" in body and "Genre_Jazz" in body
    assert client.get("/api/chat/stream", params={"text": "I love jazz."}, headers=h).status_code in (404, 405)


def test_login_is_rate_limited(client):
    auth(client, "sec_g", "rightpass1")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "sec_g", "password": "wrongpass"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "sec_g", "password": "rightpass1"})
    assert r.status_code == 429  # locked out, even with the right password
    client.app.state.app.login_failures.hits.clear()
    assert client.post("/api/auth/login", json={"username": "sec_g", "password": "rightpass1"}).status_code == 200


def test_registration_is_rate_limited(tmp_path, monkeypatch):
    monkeypatch.setenv("ONTOMEM_REGISTER_PER_HOUR", "2")
    with TestClient(create_app(str(tmp_path), seed_demo=False)) as c:
        codes = [c.post("/api/auth/register", json={"username": f"reg{i}", "password": "secret123"}).status_code
                 for i in range(3)]
    assert codes == [200, 200, 429]


def test_evaluation_runs_are_private_and_capped(client):
    a, b = auth(client, "sec_h"), auth(client, "sec_i")
    st = client.app.state.app
    assert client.get("/api/eval/runs").status_code == 401
    st.jobs["run-fake01"] = {"id": "run-fake01", "params": {}, "status": "running", "progress": "1/2",
                             "created_at": "2026-01-01T00:00:00", "by": "sec_h"}
    try:
        assert [j["id"] for j in client.get("/api/eval/runs", headers=a).json()] == ["run-fake01"]
        assert client.get("/api/eval/runs", headers=b).json() == []
        assert client.get("/api/eval/runs/run-fake01", headers=b).status_code == 404
        assert client.get("/api/eval/failures", params={"experiment": "run-fake01"}, headers=b).status_code == 404
        r = client.post("/api/eval/runs", json={"systems": ["S0"], "limit": 1}, headers=a)
        assert r.status_code == 429  # one run at a time per user
    finally:
        del st.jobs["run-fake01"]


def test_evaluation_runs_survive_a_restart(tmp_path):
    st = AppState(tmp_path, seed_demo=False)
    job = {"id": "run-x", "params": {"mode": "A"}, "status": "running", "progress": "3/9",
           "created_at": "2026-01-01T00:00:00", "by": "someone"}
    st.save_job(job, str(tmp_path / "runs" / "run-x"))
    again = AppState(tmp_path, seed_demo=False)
    assert again.jobs["run-x"]["status"] == "interrupted" and again.jobs["run-x"]["by"] == "someone"


def test_production_mode_has_no_demo_accounts_or_demo_reviewers(tmp_path, monkeypatch):
    monkeypatch.setenv("ONTOMEM_DEMO", "0")
    monkeypatch.setenv("ONTOMEM_ADMINS", "boss")
    with TestClient(create_app(str(tmp_path), seed_demo=True)) as c:
        assert c.get("/api/auth/demo-accounts").json() == []
        assert c.post("/api/auth/login", json={"username": "asha", "password": "demo1234"}).status_code == 401
        boss = c.post("/api/auth/register", json={"username": "boss", "password": "secret123"}).json()
        assert boss["account"]["is_admin"]


def test_engine_queues_are_bounded_and_erased():
    from ontomem.core.engine import MAX_QUEUE, OntoMemEngine
    from ontomem.core.events import EventStore

    e = OntoMemEngine(store=EventStore())
    e.observe("eve", "I love ayahuasca retreats.")
    assert any(x["user_id"] == "eve" for x in e.unmapped_log) and all("text" not in x for x in e.unmapped_log)
    e.erase("eve")
    assert not any(x["user_id"] == "eve" for x in e.unmapped_log)
    for i in range(MAX_QUEUE + 10):
        e.unmapped_log.append({"user_id": "x", "surface": str(i)})
    assert len(e.unmapped_log) == MAX_QUEUE
