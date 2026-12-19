# 🎯 Lead Agent

An AI agent that sells local-business lead reports through **Stripe**, from start to finish:

```
Customer picks niche + city ──► Stripe Checkout ──► webhook (signature-verified)
        ──► agent searches OpenStreetMap ──► scores every business ──► Claude writes openers
        ──► customer downloads a ranked CSV
```

**Who buys it:** web designers, marketing freelancers, agencies, and sales reps who need people to call.
The agent ranks businesses by how much they need help (no website, no https) and how easy they are to reach (phone, email).

![CI](https://github.com/momacaes9/lead-agent/actions/workflows/ci.yml/badge.svg)

## Stack
- **FastAPI** web app (`app/main.py`): checkout, webhook, and a paid-only download
- **Agent** (`app/agent.py`, `app/leads.py`): free OpenStreetMap Overpass data, scoring, optional Claude openers
- **GitHub Actions**: tests on every push, plus a weekly automated sample report
- **Render** one-click deploy (`render.yaml`)

## Run locally
```bash
pip install -r requirements.txt
cp .env.example .env        # fill in test-mode Stripe keys
uvicorn app.main:app --reload
stripe listen --forward-to localhost:8000/webhook   # Stripe CLI, prints your whsec_
```
Pay with the test card `4242 4242 4242 4242`.

Run the agent without Stripe: `python -m app.agent dentist "Austin"` → `reports/cli.csv`

## Go live
1. Stripe → Products → create **Lead report** with a one-time price (e.g. $29) → copy the `price_...` ID.
2. Deploy to Render (New → Blueprint → this repo) and set the env vars.
3. Stripe → Webhooks → add `https://YOUR-APP/webhook`, event `checkout.session.completed` → copy the signing secret into `STRIPE_WEBHOOK_SECRET`.
4. Switch to live keys when a test purchase works end to end.

## Security
- Webhooks are rejected unless the Stripe signature is valid.
- Reports are served only after Stripe confirms `payment_status == paid`.
- User input is sanitized before it goes into the Overpass query.
- Keys live only in environment variables or GitHub Secrets, never in code.

Data © OpenStreetMap contributors (ODbL).
