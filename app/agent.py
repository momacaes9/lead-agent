"""The agent: find leads, rank them, and (optionally) write a personal opening line for each with Claude."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path

from .leads import Lead, find_leads

REPORTS_DIR = Path(os.getenv("REPORTS_DIR", "reports"))
MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")


def write_pitches(leads: list[Lead], offer: str, top_n: int = 25) -> None:
    """Adds a one-line cold-outreach opener to the top leads. Skipped if no ANTHROPIC_API_KEY."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return
    import anthropic

    client = anthropic.Anthropic()
    for lead in leads[:top_n]:
        prompt = (
            f"Write ONE friendly, specific cold-email opening sentence (max 30 words) to the owner of "
            f"'{lead.name}' ({lead.category}). Facts: {', '.join(lead.reasons) or 'none'}. "
            f"We offer: {offer}. No greeting, no placeholders, no hype."
        )
        try:
            msg = client.messages.create(model=MODEL, max_tokens=120,
                                         messages=[{"role": "user", "content": prompt}])
            lead.pitch = msg.content[0].text.strip()
        except Exception as e:  # never fail a paid job because of the optional step
            lead.pitch = ""
            print(f"pitch failed for {lead.name}: {e}")


def to_csv(leads: list[Lead]) -> str:
    buf = io.StringIO()
    fields = ["score", "name", "category", "phone", "email", "website", "address", "reasons", "pitch", "lat", "lon"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for l in leads:
        w.writerow(l.row())
    return buf.getvalue()


def run_job(job_id: str, niche: str, city: str, offer: str = "a modern website and Google listing setup") -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / f"{job_id}.csv"
    try:
        leads = find_leads(niche, city)
        write_pitches(leads, offer)
        out.write_text(to_csv(leads), encoding="utf-8")
    except Exception as e:
        (REPORTS_DIR / f"{job_id}.error").write_text(str(e), encoding="utf-8")
        raise
    return out


if __name__ == "__main__":  # python -m app.agent dentist "Austin"
    import sys
    path = run_job("cli", sys.argv[1], sys.argv[2])
    print(f"wrote {path}")
