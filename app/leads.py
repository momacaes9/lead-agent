"""Find local businesses from OpenStreetMap (free, no API key) and score them as sales leads."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

import httpx

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TAG_KEYS = "shop|amenity|craft|office|healthcare|leisure|tourism"


@dataclass
class Lead:
    name: str
    category: str
    address: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    lat: float | None = None
    lon: float | None = None
    score: int = 0
    reasons: list[str] = field(default_factory=list)
    pitch: str = ""

    def row(self) -> dict:
        d = asdict(self)
        d["reasons"] = "; ".join(self.reasons)
        return d


def _safe(value: str) -> str:
    """Keep user input from breaking out of the Overpass query string."""
    cleaned = re.sub(r"[^\w\s\-'.À-ÿ]", "", value).strip()
    if not cleaned:
        raise ValueError("empty or invalid value")
    return cleaned


def build_query(niche: str, city: str, limit: int = 200) -> str:
    niche, city = _safe(niche).lower().replace(" ", "_"), _safe(city)
    return (
        f'[out:json][timeout:60];'
        f'area["name"="{city}"]["boundary"="administrative"]->.a;'
        f'nwr[~"^({TAG_KEYS})$"~"^{niche}$"]["name"](area.a);'
        f'out center tags {int(limit)};'
    )


def parse(elements: list[dict]) -> list[Lead]:
    leads, seen = [], set()
    for el in elements:
        t = el.get("tags", {})
        name = t.get("name")
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        category = next((t[k] for k in TAG_KEYS.split("|") if k in t), "")
        addr = " ".join(filter(None, [t.get("addr:housenumber"), t.get("addr:street"), t.get("addr:city")]))
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        leads.append(Lead(
            name=name,
            category=category,
            address=addr,
            phone=t.get("phone") or t.get("contact:phone", ""),
            email=t.get("email") or t.get("contact:email", ""),
            website=t.get("website") or t.get("contact:website", ""),
            lat=lat,
            lon=lon,
        ))
    return leads


def score(lead: Lead) -> Lead:
    """Higher score = better prospect for selling web/marketing services."""
    s, why = 0, []
    if not lead.website:
        s += 40; why.append("no website")
    elif lead.website.startswith("http://"):
        s += 15; why.append("website not on https")
    if lead.phone:
        s += 20; why.append("phone listed")
    if lead.email:
        s += 25; why.append("email listed")
    if lead.address:
        s += 10; why.append("has street address")
    if not (lead.phone or lead.email):
        s -= 30; why.append("no direct contact")
    lead.score, lead.reasons = max(s, 0), why
    return lead


def find_leads(niche: str, city: str, limit: int = 200, client: httpx.Client | None = None) -> list[Lead]:
    client = client or httpx.Client(timeout=90, headers={"User-Agent": "lead-agent/1.0"})
    r = client.post(OVERPASS_URL, data={"data": build_query(niche, city, limit)})
    r.raise_for_status()
    leads = [score(l) for l in parse(r.json().get("elements", []))]
    return sorted(leads, key=lambda l: l.score, reverse=True)
