#!/usr/bin/env python3
"""
pm_pricer.py

Polymarket pricer for "CLOSE ABOVE at expiry" markets using Black-Scholes
risk-neutral terminal probabilities (digital).

What you enter (all as DECIMALS, not %):
- Spot S0, strike K
- Valuation date and expiry date (YYYY-MM-DD)
- r, q (e.g. 0.0365 not 3.65)
- Call IV and Put IV (e.g. 0.2781 not 27.81)
- Polymarket YES/NO prices (0..1)

What it outputs:
- Model risk-neutral P(YES) and discounted fair values for YES and NO
- Polymarket implied probabilities (raw and normalised when YES+NO != 1)
- Clear "edge" for buying YES and buying NO

Run:
  python pm_pricer.py
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from datetime import datetime, date
from typing import Optional


# ----------------------------
# Maths
# ----------------------------

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def d2(S0: float, K: float, r: float, q: float, sigma: float, T: float) -> float:
    if S0 <= 0 or K <= 0:
        raise ValueError("S0 and K must be positive.")
    if sigma <= 0 or T <= 0:
        raise ValueError("sigma and T must be positive.")
    return (math.log(S0 / K) + (r - q - 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))


def rn_prob_finish_above(S0: float, K: float, r: float, q: float, sigma: float, T: float) -> float:
    return norm_cdf(d2(S0, K, r, q, sigma, T))


def pv_cash_or_nothing(prob: float, r: float, T: float) -> float:
    # Pays 1 at expiry if event happens
    return math.exp(-r * T) * prob


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


# ----------------------------
# Time
# ----------------------------

def parse_iso_date(s: str) -> date:
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Expected YYYY-MM-DD, got {s!r}")


def year_fraction_act365(d0: date, d1: date) -> float:
    days = (d1 - d0).days
    if days <= 0:
        raise ValueError("Expiry must be after valuation date.")
    return days / 365.0


# ----------------------------
# Input / Output models
# ----------------------------

@dataclass
class Inputs:
    market_name: str
    ticker: str
    valuation_date: str
    expiry_date: str
    S0: float
    K: float
    r: float
    q: float
    iv_call: float
    iv_put: float
    pm_yes: Optional[float]
    pm_no: Optional[float]


# ----------------------------
# UX helpers
# ----------------------------

def prompt_str(msg: str, default: Optional[str] = None) -> str:
    if default is None:
        return input(f"{msg}: ").strip()
    s = input(f"{msg} [{default}]: ").strip()
    return default if s == "" else s


def _decimal_guard(name: str, x: float, lo: float, hi: float) -> None:
    if x < lo or x > hi:
        raise ValueError(f"{name} must be in [{lo}, {hi}]. Use decimals (e.g. 0.275, not 27.5).")


def prompt_float_decimal(
    msg: str,
    example: str,
    default: Optional[float] = None,
    lo: float = 0.0,
    hi: float = 1.0,
    allow_blank: bool = False,
) -> Optional[float]:
    """
    Prompts for a float in [lo, hi], assuming the user enters decimals, not %.
    If allow_blank=True and input is blank, returns None.
    """
    while True:
        if default is None:
            raw = input(f"{msg} (e.g. {example}): ").strip()
        else:
            raw = input(f"{msg} (e.g. {example}) [{default}]: ").strip()
            if raw == "":
                raw = str(default)

        if allow_blank and raw.strip() == "":
            return None

        try:
            x = float(raw)
            _decimal_guard(msg, x, lo, hi)
            return x
        except ValueError as e:
            print(f"{e}")


def prompt_date(msg: str, default: Optional[str] = None) -> str:
    while True:
        s = prompt_str(msg, default)
        try:
            parse_iso_date(s)
            return s
        except ValueError as e:
            print(e)


def fmt(x: Optional[float], nd: int = 6) -> str:
    if x is None:
        return "-"
    return f"{x:.{nd}f}"


def fmt_pct(x: Optional[float], nd: int = 2) -> str:
    if x is None:
        return "-"
    return f"{100.0 * x:.{nd}f}%"


def table(rows, headers) -> str:
    # Simple ASCII table
    cols = len(headers)
    widths = [len(h) for h in headers]
    for r in rows:
        for i in range(cols):
            widths[i] = max(widths[i], len(str(r[i])))

    def line(sep="+", fill="-"):
        return sep + sep.join(fill * (w + 2) for w in widths) + sep

    def row(vals):
        return "| " + " | ".join(str(vals[i]).ljust(widths[i]) for i in range(cols)) + " |"

    out = [line(), row(headers), line()]
    for r in rows:
        out.append(row(r))
    out.append(line())
    return "\n".join(out)


# ----------------------------
# Core logic
# ----------------------------

def compute_pm_probs(pm_yes: Optional[float], pm_no: Optional[float]) -> dict:
    """
    Returns:
      - p_yes_raw: pm_yes if provided
      - p_no_raw:  pm_no if provided
      - p_yes_norm: yes/(yes+no) if both provided and sum>0
      - p_no_norm:  no/(yes+no) if both provided and sum>0
      - overround: yes+no if both provided else None
    """
    p_yes_raw = pm_yes
    p_no_raw = pm_no

    p_yes_norm = None
    p_no_norm = None
    overround = None

    if pm_yes is not None and pm_no is not None:
        overround = pm_yes + pm_no
        if overround > 0:
            p_yes_norm = clamp01(pm_yes / overround)
            p_no_norm = clamp01(pm_no / overround)

    return {
        "p_yes_raw": p_yes_raw,
        "p_no_raw": p_no_raw,
        "p_yes_norm": p_yes_norm,
        "p_no_norm": p_no_norm,
        "overround": overround,
    }


def verdict_yes(edge_pv_yes: Optional[float], edge_prob_yes: Optional[float]) -> str:
    if edge_pv_yes is None or edge_prob_yes is None:
        return "-"
    # You should later calibrate these vs your real fees + spread
    if edge_pv_yes >= 0.02 and edge_prob_yes >= 0.03:
        return "BUY YES (cheap)"
    if edge_pv_yes <= -0.02 and edge_prob_yes <= -0.03:
        return "AVOID YES (expensive)"
    return "MEH / small edge"


def verdict_no(edge_pv_no: Optional[float], edge_prob_no: Optional[float]) -> str:
    if edge_pv_no is None or edge_prob_no is None:
        return "-"
    if edge_pv_no >= 0.02 and edge_prob_no >= 0.03:
        return "BUY NO (cheap)"
    if edge_pv_no <= -0.02 and edge_prob_no <= -0.03:
        return "AVOID NO (expensive)"
    return "MEH / small edge"


def main() -> None:
    today = date.today().strftime("%Y-%m-%d")

    print("\nPolymarket pricer - CLOSE ABOVE at expiry\n")
    print("Inputs must be DECIMALS, not percentages.")
    print("Example: 27.81% IV -> enter 0.2781\n")

    inp = Inputs(
        market_name=prompt_str("Market name", "GOOGL close > K"),
        ticker=prompt_str("Underlying ticker", "GOOGL"),
        valuation_date=prompt_date("Valuation date (YYYY-MM-DD)", today),
        expiry_date=prompt_date("Expiry date (YYYY-MM-DD)"),
        S0=float(prompt_str("Spot price S0", "332.78")),
        K=float(prompt_str("Strike level K", "340")),
        r=float(prompt_float_decimal("Risk-free rate r", "0.0365", default=0.0365, lo=0.0, hi=1.0) or 0.0),
        q=float(prompt_float_decimal("Dividend yield q", "0.00", default=0.0, lo=0.0, hi=1.0) or 0.0),
        iv_call=float(prompt_float_decimal("Call IV near strike/expiry", "0.2781", default=None, lo=0.000001, hi=2.0) or 0.0),
        iv_put=float(prompt_float_decimal("Put IV near strike/expiry", "0.2709", default=None, lo=0.000001, hi=2.0) or 0.0),
        pm_yes=prompt_float_decimal("Polymarket YES price", "0.50", default=None, lo=0.0, hi=1.0, allow_blank=True),
        pm_no=prompt_float_decimal("Polymarket NO price", "0.52", default=None, lo=0.0, hi=1.0, allow_blank=True),
    )

    # Time
    vd = parse_iso_date(inp.valuation_date)
    ed = parse_iso_date(inp.expiry_date)
    T = year_fraction_act365(vd, ed)

    # Vol from call/put IVs
    sigma = 0.5 * (inp.iv_call + inp.iv_put)

    # Model probabilities and PVs
    p_yes = rn_prob_finish_above(inp.S0, inp.K, inp.r, inp.q, sigma, T)
    p_no = 1.0 - p_yes

    pv_yes = pv_cash_or_nothing(p_yes, inp.r, T)
    pv_no = pv_cash_or_nothing(p_no, inp.r, T)

    # PM implied probabilities
    pm = compute_pm_probs(inp.pm_yes, inp.pm_no)

    # Edges vs RAW side price (what you can actually trade)
    edge_prob_yes_raw = (p_yes - pm["p_yes_raw"]) if pm["p_yes_raw"] is not None else None
    edge_prob_no_raw = (p_no - pm["p_no_raw"]) if pm["p_no_raw"] is not None else None

    edge_pv_yes = (pv_yes - inp.pm_yes) if inp.pm_yes is not None else None
    edge_pv_no = (pv_no - inp.pm_no) if inp.pm_no is not None else None

    # Also edges vs NORMALISED implied probs (diagnostic only)
    edge_prob_yes_norm = (p_yes - pm["p_yes_norm"]) if pm["p_yes_norm"] is not None else None
    edge_prob_no_norm = (p_no - pm["p_no_norm"]) if pm["p_no_norm"] is not None else None

    # Sensitivity (sigma +/- 0.03)
    bump = 0.03
    sig_m = max(1e-6, sigma - bump)
    sig_p = sigma + bump

    p_yes_m = rn_prob_finish_above(inp.S0, inp.K, inp.r, inp.q, sig_m, T)
    p_yes_p = rn_prob_finish_above(inp.S0, inp.K, inp.r, inp.q, sig_p, T)
    pv_yes_m = pv_cash_or_nothing(p_yes_m, inp.r, T)
    pv_yes_p = pv_cash_or_nothing(p_yes_p, inp.r, T)

    # ----------------------------
    # Output
    # ----------------------------

    print("\n" + "=" * 60)
    print("Polymarket Close-Above Pricer (Black-Scholes digital)")
    print("=" * 60 + "\n")

    meta_rows = [
        ["Market", inp.market_name],
        ["Ticker", inp.ticker],
        ["Valuation date", inp.valuation_date],
        ["Expiry date", inp.expiry_date],
        ["Time to expiry (T)", f"{T:.6f} years (~{int(round(T*365))} days)"],
    ]
    print(table(meta_rows, ["Field", "Value"]))
    print()

    input_rows = [
        ["Spot S0", f"{inp.S0:.6f}"],
        ["Strike K", f"{inp.K:.6f}"],
        ["r (decimal)", f"{inp.r:.6f}"],
        ["q (decimal)", f"{inp.q:.6f}"],
        ["Call IV (decimal)", f"{inp.iv_call:.6f}"],
        ["Put IV (decimal)", f"{inp.iv_put:.6f}"],
        ["Sigma used = avg(call, put)", f"{sigma:.6f}"],
    ]
    print(table(input_rows, ["Inputs", "Value"]))
    print()

    model_rows = [
        ["P(YES) = P(S_T > K)", fmt(p_yes, 6), fmt_pct(p_yes, 2)],
        ["P(NO)  = 1 - P(YES)", fmt(p_no, 6), fmt_pct(p_no, 2)],
        ["Fair PV YES = e^{-rT} P(YES)", fmt(pv_yes, 6), ""],
        ["Fair PV NO  = e^{-rT} P(NO)", fmt(pv_no, 6), ""],
    ]
    print(table(model_rows, ["Model (risk-neutral)", "Value", "As %"]))
    print()

    pm_rows = [
        ["YES price", fmt(inp.pm_yes, 6), fmt_pct(inp.pm_yes, 2) if inp.pm_yes is not None else "-"],
        ["NO price", fmt(inp.pm_no, 6), fmt_pct(inp.pm_no, 2) if inp.pm_no is not None else "-"],
        ["Overround (YES+NO)", fmt(pm["overround"], 6), ""],
        ["Implied PYES (raw)", fmt(pm["p_yes_raw"], 6), fmt_pct(pm["p_yes_raw"], 2)],
        ["Implied PYES (normalised)", fmt(pm["p_yes_norm"], 6), fmt_pct(pm["p_yes_norm"], 2)],
        ["Implied PNO  (raw)", fmt(pm["p_no_raw"], 6), fmt_pct(pm["p_no_raw"], 2)],
        ["Implied PNO  (normalised)", fmt(pm["p_no_norm"], 6), fmt_pct(pm["p_no_norm"], 2)],
    ]
    print(table(pm_rows, ["Polymarket", "Value", "As %"]))
    print()

    edge_rows = [
        ["YES", fmt(edge_prob_yes_raw, 6), fmt_pct(edge_prob_yes_raw, 2), fmt(edge_pv_yes, 6), verdict_yes(edge_pv_yes, edge_prob_yes_raw)],
        ["NO",  fmt(edge_prob_no_raw, 6),  fmt_pct(edge_prob_no_raw, 2),  fmt(edge_pv_no, 6),  verdict_no(edge_pv_no, edge_prob_no_raw)],
    ]
    print(table(edge_rows, ["Trade", "Prob edge (model - raw)", "Prob edge %pts", "PV edge (fair - PM)", "Verdict"]))
    print()

    diag_rows = [
        ["YES", fmt(edge_prob_yes_norm, 6), fmt_pct(edge_prob_yes_norm, 2)],
        ["NO",  fmt(edge_prob_no_norm, 6),  fmt_pct(edge_prob_no_norm, 2)],
    ]
    print(table(diag_rows, ["Diagnostic only", "Prob edge vs normalised", "As %pts"]))
    print()

    sens_rows = [
        [f"sigma - {bump:.2f}", f"{sig_m:.6f}", fmt(p_yes_m, 6), fmt(pv_yes_m, 6)],
        [f"sigma + {bump:.2f}", f"{sig_p:.6f}", fmt(p_yes_p, 6), fmt(pv_yes_p, 6)],
    ]
    print(table(sens_rows, ["Sensitivity", "sigma", "P(YES)", "Fair PV YES"]))
    print()

    # Small warning if user used non-bracketing IVs by accident (heuristic)
    if sigma > 1.5:
        print("Warning: sigma is extremely high. Did you accidentally enter percentages (e.g. 27.5) instead of decimals (0.275)?\n")

    print("Done.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)
