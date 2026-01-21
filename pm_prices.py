#!/usr/bin/env python3
"""
polymarket_ladder_prices.py

Interactive script:
- You paste a Polymarket EVENT URL (the ladder page).
- It prints a clean table: Strike + YES bid/ask + NO bid/ask for every strike in that ladder.

Example URL:
  https://polymarket.com/event/googl-above-in-january-2026

You can also paste a URL that includes a specific strike market:
  https://polymarket.com/event/googl-above-in-january-2026/googl-above-320-on-january-30-2026
It will still fetch the full ladder (event).

Notes on CLOB /price:
- Empirically (from your outputs), /price side=BUY behaves like the token's *bid*,
  and /price side=SELL behaves like the token's *ask*.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

GAMMA_BASE = "https://gamma-api.polymarket.com"
CLOB_BASE = "https://clob.polymarket.com"


# -----------------------------
# Data containers
# -----------------------------

@dataclass(frozen=True)
class TokenBBO:
    bid: float
    ask: float


@dataclass(frozen=True)
class LadderRow:
    strike: Optional[float]
    yes: TokenBBO
    no: TokenBBO


# -----------------------------
# URL parsing
# -----------------------------

def extract_event_slug_from_url(url: str) -> str:
    """
    Accepts a full Polymarket URL and extracts the event slug.
    Works for:
      /event/<event-slug>
      /event/<event-slug>/<market-slug>
    """
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("Please paste a full URL starting with https://")

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    # Expect something like ["event", "<event-slug>", ...]
    try:
        idx = parts.index("event")
        return parts[idx + 1]
    except (ValueError, IndexError):
        raise ValueError("URL format not recognised. Expected /event/<event-slug> in the path.")


# -----------------------------
# HTTP helpers
# -----------------------------

def get_json(session: requests.Session, url: str, params: Optional[Dict[str, str]] = None, timeout: int = 20) -> Any:
    r = session.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


# -----------------------------
# Token id extraction (robust)
# -----------------------------

def parse_clob_token_ids(raw: Any) -> Optional[Tuple[str, str]]:
    """
    Handles common shapes:
      - ["id_yes", "id_no"]
      - '["id_yes","id_no"]'
      - "id_yes,id_no"
      - {"Yes": "...", "No": "..."} (rare)
    """
    if raw is None:
        return None

    if isinstance(raw, list) and len(raw) >= 2:
        return str(raw[0]), str(raw[1])

    if isinstance(raw, dict):
        for yk, nk in (("Yes", "No"), ("YES", "NO"), ("yes", "no")):
            if yk in raw and nk in raw:
                return str(raw[yk]), str(raw[nk])

    if isinstance(raw, str):
        s = raw.strip()

        if s.startswith("[") and s.endswith("]"):
            try:
                arr = json.loads(s)
                if isinstance(arr, list) and len(arr) >= 2:
                    return str(arr[0]), str(arr[1])
            except json.JSONDecodeError:
                pass

        if "," in s:
            parts = [p.strip() for p in s.split(",") if p.strip()]
            if len(parts) >= 2:
                return str(parts[0]), str(parts[1])

    return None


def extract_yes_no_token_ids(market_obj: Dict[str, Any]) -> Tuple[str, str]:
    candidates = [
        market_obj.get("clobTokenIds"),
        market_obj.get("clob_token_ids"),
    ]
    for c in candidates:
        parsed = parse_clob_token_ids(c)
        if parsed:
            return parsed

    # Shallow fallback scan
    for k, v in market_obj.items():
        lk = k.lower()
        if "clob" in lk and "token" in lk:
            parsed = parse_clob_token_ids(v)
            if parsed:
                return parsed

    raise ValueError(f"Could not find YES/NO token ids in market object. Keys: {sorted(market_obj.keys())}")


# -----------------------------
# Strike extraction (best-effort)
# -----------------------------

_STRIKE_RE = re.compile(r"(?i)\b(close|finish)\s+above\s+\$?\s*([0-9]+(?:\.[0-9]+)?)")

def extract_strike(market_obj: Dict[str, Any]) -> Optional[float]:
    # Try obvious fields first
    for key in ("strike", "strikePrice", "strike_price", "target", "threshold"):
        if key in market_obj:
            try:
                return float(market_obj[key])
            except Exception:
                pass

    # Fall back to parsing the question/title
    text = str(market_obj.get("question") or market_obj.get("title") or "")
    m = _STRIKE_RE.search(text)
    if not m:
        return None
    try:
        return float(m.group(2))
    except ValueError:
        return None


# -----------------------------
# CLOB price fetching
# -----------------------------

def clob_price(session: requests.Session, token_id: str, side: str) -> float:
    """
    side=BUY / side=SELL
    """
    data = get_json(session, f"{CLOB_BASE}/price", params={"token_id": token_id, "side": side.upper()})
    return float(data["price"])


def fetch_token_bbo(session: requests.Session, token_id: str) -> TokenBBO:
    """
    Mapping fixed to match your observed behaviour:
      /price side=BUY  -> bid
      /price side=SELL -> ask
    """
    bid = clob_price(session, token_id, "BUY")
    ask = clob_price(session, token_id, "SELL")
    return TokenBBO(bid=bid, ask=ask)


# -----------------------------
# Output formatting
# -----------------------------

def format_table(headers: List[str], rows: List[List[str]]) -> str:
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))

    def line() -> str:
        return "+" + "+".join("-" * (w + 2) for w in widths) + "+"

    def row(vals: List[str]) -> str:
        return "| " + " | ".join(vals[i].rjust(widths[i]) for i in range(len(headers))) + " |"

    out = [line(), row(headers), line()]
    for r in rows:
        out.append(row(r))
    out.append(line())
    return "\n".join(out)


# -----------------------------
# Fetch Ladder (importable)
# -----------------------------

def fetch_ladder(url: str) -> List[LadderRow]:
    """
    Fetch all strikes and prices from a Polymarket event URL.
    Returns list of LadderRow sorted by strike.
    """
    event_slug = extract_event_slug_from_url(url)
    
    with requests.Session() as session:
        event = get_json(session, f"{GAMMA_BASE}/events/slug/{event_slug}")
        markets = event.get("markets")
        if not isinstance(markets, list) or not markets:
            raise ValueError("No markets found in event")
        
        rows: List[LadderRow] = []
        for m in markets:
            try:
                yes_id, no_id = extract_yes_no_token_ids(m)
                yes_bbo = fetch_token_bbo(session, yes_id)
                no_bbo = fetch_token_bbo(session, no_id)
                strike = extract_strike(m)
                if strike is not None:
                    rows.append(LadderRow(strike=strike, yes=yes_bbo, no=no_bbo))
            except:
                continue
        
        rows.sort(key=lambda r: r.strike if r.strike else 1e30)
        return rows


# -----------------------------
# Main
# -----------------------------

def main() -> None:
    url = input("Paste Polymarket EVENT URL: ").strip()
    if not url:
        raise SystemExit("No URL provided.")

    try:
        event_slug = extract_event_slug_from_url(url)
    except ValueError as e:
        raise SystemExit(f"Invalid URL: {e}")

    with requests.Session() as session:
        # Fetch event (ladder) details
        event = get_json(session, f"{GAMMA_BASE}/events/slug/{event_slug}")
        markets = event.get("markets")
        if not isinstance(markets, list) or not markets:
            raise SystemExit("Event found, but no markets returned (unexpected).")

        rows: List[LadderRow] = []
        failures: List[str] = []

        for m in markets:
            try:
                yes_id, no_id = extract_yes_no_token_ids(m)

                yes_bbo = fetch_token_bbo(session, yes_id)
                no_bbo = fetch_token_bbo(session, no_id)

                strike = extract_strike(m)

                rows.append(LadderRow(
                    strike=strike,
                    yes=yes_bbo,
                    no=no_bbo
                ))
            except Exception as ex:
                failures.append(f"{m.get('slug', '(unknown)')}: {ex}")

        # Sort by strike (unknown strikes at the end)
        def key_fn(r: LadderRow) -> float:
            return r.strike if r.strike is not None else 1e30

        rows.sort(key=key_fn)

        # Build display
        display_rows: List[List[str]] = []
        for r in rows:
            strike_str = f"{r.strike:.2f}" if r.strike is not None else "-"
            display_rows.append([
                strike_str,
                f"{r.yes.bid:.4f}",
                f"{r.yes.ask:.4f}",
                f"{r.no.bid:.4f}",
                f"{r.no.ask:.4f}",
            ])

        title = event.get("title") or event.get("question") or "(no title)"
        print("\nEvent:", title)
        print(format_table(
            headers=["Strike", "YES bid", "YES ask", "NO bid", "NO ask"],
            rows=display_rows
        ))

        if failures:
            print("\nSome markets failed to fetch (usually missing token ids or transient API hiccups):")
            for msg in failures[:10]:
                print(" -", msg)
            if len(failures) > 10:
                print(f" ... and {len(failures) - 10} more")


if __name__ == "__main__":
    main()
