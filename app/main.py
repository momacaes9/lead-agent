"""Web app: customer pays with Stripe Checkout -> webhook starts the agent -> customer downloads the CSV."""
from __future__ import annotations

import html
import os
import re

import stripe
from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from .agent import REPORTS_DIR, run_job

stripe.api_key = os.getenv("STRIPE_SECRET_KEY", "")
WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
PRICE_ID = os.getenv("STRIPE_PRICE_ID", "")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
SESSION_RE = re.compile(r"^cs_(test|live)_[A-Za-z0-9]+$")

app = FastAPI(title="Lead Agent")

PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Lead Agent</title><style>body{{font:16px system-ui;max-width:560px;margin:60px auto;padding:0 16px}}
input,button{{font:inherit;padding:10px;width:100%;margin:6px 0;box-sizing:border-box}}button{{background:#111;color:#fff;border:0;border-radius:6px}}</style></head>
<body>{body}</body></html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE.format(body="""
<h1>Local business leads, ready to call</h1>
<p>Pick a business type and a city. Our agent finds every match, ranks who most needs your service
(no website, reachable by phone or email) and writes an opening line for the top 25.</p>
<form method=post action=/checkout>
<input name=niche placeholder="Business type, e.g. dentist, restaurant, hairdresser" required>
<input name=city placeholder="City, e.g. Austin" required>
<button>Get my lead report</button></form>""")


@app.post("/checkout")
def checkout(niche: str = Form(...), city: str = Form(...)):
    if not PRICE_ID:
        raise HTTPException(500, "STRIPE_PRICE_ID not set")
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{"price": PRICE_ID, "quantity": 1}],
        metadata={"niche": niche[:60], "city": city[:60]},
        success_url=f"{BASE_URL}/success?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{BASE_URL}/",
    )
    return RedirectResponse(session.url, status_code=303)


@app.post("/webhook")
async def webhook(request: Request, background: BackgroundTasks):
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "invalid signature")

    if event["type"] == "checkout.session.completed":
        s = event["data"]["object"]
        s = s.to_dict() if hasattr(s, "to_dict") else dict(s)
        if s.get("payment_status") == "paid":
            md = s.get("metadata") or {}
            background.add_task(run_job, s["id"], md.get("niche", ""), md.get("city", ""))
    return {"received": True}


def _check_paid(session_id: str):
    if not SESSION_RE.match(session_id):
        raise HTTPException(404)
    s = stripe.checkout.Session.retrieve(session_id)
    if s.payment_status != "paid":
        raise HTTPException(402, "payment not completed")


@app.get("/success", response_class=HTMLResponse)
def success(session_id: str):
    _check_paid(session_id)
    link = f"/report/{html.escape(session_id)}"
    return PAGE.format(body=f"""<h1>Payment received ✓</h1>
<p>Your agent is working. Reports take 1–3 minutes.</p>
<p><a href="{link}">Download your report</a> (refresh if it says it's still running). Bookmark this page.</p>""")


@app.get("/report/{session_id}")
def report(session_id: str):
    _check_paid(session_id)
    csv_path = REPORTS_DIR / f"{session_id}.csv"
    if csv_path.exists():
        return Response(csv_path.read_text(encoding="utf-8"), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=leads.csv"})
    if (REPORTS_DIR / f"{session_id}.error").exists():
        return PlainTextResponse("Something went wrong with your report. Reply to your receipt email and we'll fix or refund it.", 500)
    return PlainTextResponse("Still running... refresh in a minute.", 202)


@app.get("/health")
def health():
    return {"ok": True}
