import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import leads, main
from app.agent import to_csv

SAMPLE = [
    {"type": "node", "lat": 1, "lon": 2, "tags": {"name": "Smile Dental", "amenity": "dentist",
                                                  "phone": "+1 555", "addr:street": "Main St"}},
    {"type": "way", "center": {"lat": 3, "lon": 4}, "tags": {"name": "Big Teeth", "amenity": "dentist",
                                                            "website": "https://bigteeth.com"}},
    {"type": "node", "tags": {"name": "smile dental", "amenity": "dentist"}},  # duplicate
    {"type": "node", "tags": {"amenity": "dentist"}},  # no name
]


def test_parse_dedupes_and_reads_center():
    out = leads.parse(SAMPLE)
    assert [l.name for l in out] == ["Smile Dental", "Big Teeth"]
    assert out[1].lat == 3


def test_scoring_prefers_no_website_with_contact():
    a, b = [leads.score(l) for l in leads.parse(SAMPLE)]
    assert a.score > b.score
    assert "no website" in a.reasons
    assert "no direct contact" in b.reasons


def test_query_rejects_injection():
    q = leads.build_query('dentist"];out;', "Austin")
    assert '"];out;' not in q.split("~")[2]
    with pytest.raises(ValueError):
        leads.build_query("!!!", "Austin")


def test_csv_has_header_and_rows():
    text = to_csv([leads.score(l) for l in leads.parse(SAMPLE)])
    assert text.splitlines()[0].startswith("score,name")
    assert len(text.splitlines()) == 3


def _signed(payload: dict, secret: str):
    body = json.dumps(payload)
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
    return body, f"t={ts},v1={sig}"


def test_webhook_starts_job_only_when_signed_and_paid(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", "whsec_test")
    calls = []
    monkeypatch.setattr(main, "run_job", lambda *a: calls.append(a))
    client = TestClient(main.app)

    event = {"id": "evt_1", "object": "event", "type": "checkout.session.completed",
             "data": {"object": {"id": "cs_test_abc", "object": "checkout.session", "payment_status": "paid",
                                 "metadata": {"niche": "dentist", "city": "Austin"}}}}
    body, header = _signed(event, "whsec_test")

    assert client.post("/webhook", content=body, headers={"stripe-signature": "t=1,v1=bad"}).status_code == 400
    assert client.post("/webhook", content=body, headers={"stripe-signature": header}).status_code == 200
    assert calls == [("cs_test_abc", "dentist", "Austin")]


def test_report_requires_payment(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "REPORTS_DIR", tmp_path)
    status = {"v": "unpaid"}
    monkeypatch.setattr(main.stripe.checkout.Session, "retrieve",
                        lambda sid: SimpleNamespace(payment_status=status["v"]))
    client = TestClient(main.app)

    assert client.get("/report/not-a-session").status_code == 404
    assert client.get("/report/cs_test_abc").status_code == 402
    status["v"] = "paid"
    assert client.get("/report/cs_test_abc").status_code == 202
    (tmp_path / "cs_test_abc.csv").write_text("score,name\n90,X\n")
    r = client.get("/report/cs_test_abc")
    assert r.status_code == 200 and "90,X" in r.text
