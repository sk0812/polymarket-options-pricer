#!/usr/bin/env python3
"""
Black-Scholes digital option pricing model for Polymarket.
Run directly for CLI mode: python model.py
"""
import math
import sys
from datetime import datetime, date
from typing import Optional
from dataclasses import dataclass


# ----------------------------
# Maths
# ----------------------------

def norm_cdf(x: float) -> float:
    """Standard normal cumulative distribution function."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def d2(S0: float, K: float, r: float, q: float, sigma: float, T: float) -> float:
    """Calculate d2 for Black-Scholes."""
    if S0 <= 0 or K <= 0:
        raise ValueError("S0 and K must be positive.")
    if sigma <= 0 or T <= 0:
        raise ValueError("sigma and T must be positive.")
    return (math.log(S0 / K) + (r - q - 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))


def rn_prob_finish_above(S0: float, K: float, r: float, q: float, sigma: float, T: float) -> float:
    """Risk-neutral probability that S_T > K."""
    return norm_cdf(d2(S0, K, r, q, sigma, T))


def pv_cash_or_nothing(prob: float, r: float, T: float) -> float:
    """Present value of a cash-or-nothing digital option."""
    return math.exp(-r * T) * prob


def clamp01(x: float) -> float:
    """Clamp value to [0, 1]."""
    return max(0.0, min(1.0, x))


# ----------------------------
# Time
# ----------------------------

def parse_iso_date(s: str) -> date:
    """Parse ISO date string (YYYY-MM-DD)."""
    return datetime.strptime(s.strip(), "%Y-%m-%d").date()


def year_fraction_act365(d0: date, d1: date) -> float:
    """Calculate year fraction using ACT/365 convention."""
    days = (d1 - d0).days
    if days <= 0:
        raise ValueError("Expiry must be after valuation date.")
    return days / 365.0


# ----------------------------
# Helpers
# ----------------------------

def compute_pm_probs(pm_yes: float, pm_no: float) -> dict:
    """Compute normalized probabilities from Polymarket prices."""
    overround = pm_yes + pm_no
    p_yes_norm = clamp01(pm_yes / overround) if overround > 0 else None
    p_no_norm = clamp01(pm_no / overround) if overround > 0 else None
    return {
        "p_yes_raw": pm_yes,
        "p_no_raw": pm_no,
        "p_yes_norm": p_yes_norm,
        "p_no_norm": p_no_norm,
        "overround": overround,
    }


def verdict(edge_pv: float, edge_prob: float, side: str) -> str:
    """Determine trading verdict based on edge."""
    if edge_pv >= 0.02 and edge_prob >= 0.03:
        return f"BUY {side} (cheap)"
    if edge_pv <= -0.02 and edge_prob <= -0.03:
        return f"AVOID {side} (expensive)"
    return "Neutral"


def parse_pm_price(s: str) -> float:
    """Parse Polymarket price in [0, 1] range."""
    s = s.strip()
    if s == "":
        raise ValueError("Polymarket price is required.")
    x = float(s)
    if not (0.0 <= x <= 1.0):
        raise ValueError("Polymarket prices must be in [0, 1].")
    return x


def format_val(val, decimals: int = 6) -> str:
    """Format value for display."""
    if val is None:
        return "—"
    return f"{val:.{decimals}f}"


# ----------------------------
# Core Pricing Function
# ----------------------------

@dataclass
class PricingResult:
    """Result of digital option pricing."""
    # Inputs
    T: float
    days: int
    sigma: float
    
    # Model outputs
    p_yes: float
    p_no: float
    pv_yes: float
    pv_no: float
    
    # Polymarket
    pm: dict
    
    # Edges
    edge_prob_yes: float
    edge_prob_no: float
    edge_pv_yes: float
    edge_pv_no: float
    verdict_yes: str
    verdict_no: str
    
    # Sensitivity
    sig_m: float
    sig_p: float
    p_yes_m: float
    p_yes_p: float
    pv_yes_m: float
    pv_yes_p: float


def price_digital(
    valuation_date: date,
    expiry_date: date,
    S0: float,
    K: float,
    r: float,
    q: float,
    iv_call_pct: float,
    iv_put_pct: float,
    pm_yes: float,
    pm_no: float,
) -> PricingResult:
    """
    Price a digital option (close above strike at expiry).
    
    Args:
        valuation_date: Current date
        expiry_date: Option expiry date
        S0: Spot price
        K: Strike price
        r: Risk-free rate (decimal)
        q: Dividend yield (decimal)
        iv_call_pct: Call IV as percentage (e.g., 28.5 for 28.5%)
        iv_put_pct: Put IV as percentage (e.g., 27.8 for 27.8%)
        pm_yes: Polymarket YES price (0-1)
        pm_no: Polymarket NO price (0-1)
    
    Returns:
        PricingResult with all calculated values
    """
    # Time
    T = year_fraction_act365(valuation_date, expiry_date)
    days = int(round(T * 365))
    
    # Volatility
    sigma = 0.5 * (iv_call_pct + iv_put_pct) / 100.0
    
    # Model probabilities and PVs
    p_yes = rn_prob_finish_above(S0, K, r, q, sigma, T)
    p_no = 1.0 - p_yes
    pv_yes = pv_cash_or_nothing(p_yes, r, T)
    pv_no = pv_cash_or_nothing(p_no, r, T)
    
    # Polymarket implied
    pm = compute_pm_probs(pm_yes, pm_no)
    
    # Edges
    edge_prob_yes = p_yes - pm_yes
    edge_prob_no = p_no - pm_no
    edge_pv_yes = pv_yes - pm_yes
    edge_pv_no = pv_no - pm_no
    
    verdict_yes = verdict(edge_pv_yes, edge_prob_yes, "YES")
    verdict_no = verdict(edge_pv_no, edge_prob_no, "NO")
    
    # Sensitivity (sigma ± 3%)
    bump = 0.03
    sig_m = max(1e-6, sigma - bump)
    sig_p = sigma + bump
    p_yes_m = rn_prob_finish_above(S0, K, r, q, sig_m, T)
    p_yes_p = rn_prob_finish_above(S0, K, r, q, sig_p, T)
    pv_yes_m = pv_cash_or_nothing(p_yes_m, r, T)
    pv_yes_p = pv_cash_or_nothing(p_yes_p, r, T)
    
    return PricingResult(
        T=T, days=days, sigma=sigma,
        p_yes=p_yes, p_no=p_no, pv_yes=pv_yes, pv_no=pv_no,
        pm=pm,
        edge_prob_yes=edge_prob_yes, edge_prob_no=edge_prob_no,
        edge_pv_yes=edge_pv_yes, edge_pv_no=edge_pv_no,
        verdict_yes=verdict_yes, verdict_no=verdict_no,
        sig_m=sig_m, sig_p=sig_p,
        p_yes_m=p_yes_m, p_yes_p=p_yes_p,
        pv_yes_m=pv_yes_m, pv_yes_p=pv_yes_p,
    )


# ----------------------------
# CLI Helpers
# ----------------------------

def prompt_str(msg: str, default: Optional[str] = None) -> str:
    """Prompt for a string input."""
    if default is None:
        return input(f"{msg}: ").strip()
    s = input(f"{msg} [{default}]: ").strip()
    return default if s == "" else s


def prompt_float(msg: str, default: Optional[float] = None, lo: float = None, hi: float = None) -> float:
    """Prompt for a float input with optional bounds."""
    while True:
        if default is not None:
            raw = input(f"{msg} [{default}]: ").strip()
            if raw == "":
                return default
        else:
            raw = input(f"{msg}: ").strip()
            if raw == "":
                print("  Value required.")
                continue
        try:
            x = float(raw)
            if lo is not None and x < lo:
                print(f"  Must be >= {lo}")
                continue
            if hi is not None and x > hi:
                print(f"  Must be <= {hi}")
                continue
            return x
        except ValueError:
            print("  Invalid number, try again.")


def prompt_date(msg: str, default: Optional[str] = None) -> str:
    """Prompt for a date in YYYY-MM-DD format."""
    while True:
        s = prompt_str(msg, default)
        if s == "":
            print("  Value required.")
            continue
        try:
            parse_iso_date(s)
            return s
        except ValueError:
            print("  Invalid date, use YYYY-MM-DD format.")


def table(rows, headers) -> str:
    """Format rows as an ASCII table."""
    cols = len(headers)
    widths = [len(h) for h in headers]
    for r in rows:
        for i in range(cols):
            widths[i] = max(widths[i], len(str(r[i])))
    
    def line():
        return "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    
    def row(vals):
        return "| " + " | ".join(str(vals[i]).ljust(widths[i]) for i in range(cols)) + " |"
    
    out = [line(), row(headers), line()]
    for r in rows:
        out.append(row(r))
    out.append(line())
    return "\n".join(out)


def fmt_pct(x: Optional[float], nd: int = 2) -> str:
    """Format as percentage."""
    if x is None:
        return "-"
    return f"{100.0 * x:.{nd}f}%"


# ----------------------------
# CLI Main
# ----------------------------

def main() -> None:
    today = date.today().strftime("%Y-%m-%d")
    
    print("\n" + "=" * 50)
    print("  Polymarket Pricer - Close Above at Expiry")
    print("  Black-Scholes Digital Option")
    print("=" * 50 + "\n")
    
    # Inputs (only valuation date, r, q have defaults)
    valuation_str = prompt_date("Valuation date (YYYY-MM-DD)", today)
    expiry_str = prompt_date("Expiry date (YYYY-MM-DD)")
    
    S0 = prompt_float("Spot price (S₀)", lo=0.01)
    K = prompt_float("Strike (K)", lo=0.01)
    
    r = prompt_float("Risk-free rate (r, decimal)", default=0.0355, lo=0.0, hi=1.0)
    q = prompt_float("Dividend yield (q, decimal)", default=0.0, lo=0.0, hi=1.0)
    
    iv_call_pct = prompt_float("Call IV (%)", lo=0.01, hi=300.0)
    iv_put_pct = prompt_float("Put IV (%)", lo=0.01, hi=300.0)
    
    print("\nPolymarket prices (0 to 1):")
    pm_yes = prompt_float("  YES price", lo=0.0, hi=1.0)
    pm_no = prompt_float("  NO price", lo=0.0, hi=1.0)
    
    # Calculate
    valuation_date = parse_iso_date(valuation_str)
    expiry_date = parse_iso_date(expiry_str)
    
    result = price_digital(
        valuation_date=valuation_date,
        expiry_date=expiry_date,
        S0=S0, K=K, r=r, q=q,
        iv_call_pct=iv_call_pct,
        iv_put_pct=iv_put_pct,
        pm_yes=pm_yes,
        pm_no=pm_no,
    )
    
    # Output
    print("\n" + "=" * 50)
    print("  RESULTS")
    print("=" * 50 + "\n")
    
    # Inputs summary
    input_rows = [
        ["Valuation", valuation_str],
        ["Expiry", expiry_str],
        ["T (years)", f"{result.T:.6f} (~{result.days} days)"],
        ["Spot S₀", f"{S0:.2f}"],
        ["Strike K", f"{K:.2f}"],
        ["r", f"{r:.4f}"],
        ["q", f"{q:.4f}"],
        ["Call IV", f"{iv_call_pct:.2f}%"],
        ["Put IV", f"{iv_put_pct:.2f}%"],
        ["σ (avg)", f"{result.sigma:.6f}"],
    ]
    print(table(input_rows, ["Input", "Value"]))
    print()
    
    # Model output
    model_rows = [
        ["P(YES) = P(S_T > K)", format_val(result.p_yes, 6), fmt_pct(result.p_yes)],
        ["P(NO) = 1 - P(YES)", format_val(result.p_no, 6), fmt_pct(result.p_no)],
        ["Fair PV YES", format_val(result.pv_yes, 6), ""],
        ["Fair PV NO", format_val(result.pv_no, 6), ""],
    ]
    print(table(model_rows, ["Model (risk-neutral)", "Value", "As %"]))
    print()
    
    # Polymarket
    pm_rows = [
        ["YES price", format_val(pm_yes, 4), fmt_pct(pm_yes)],
        ["NO price", format_val(pm_no, 4), fmt_pct(pm_no)],
        ["Overround", format_val(result.pm["overround"], 4), ""],
        ["P(YES) norm", format_val(result.pm["p_yes_norm"], 4), fmt_pct(result.pm["p_yes_norm"])],
        ["P(NO) norm", format_val(result.pm["p_no_norm"], 4), fmt_pct(result.pm["p_no_norm"])],
    ]
    print(table(pm_rows, ["Polymarket", "Value", "As %"]))
    print()
    
    # Edges
    edge_rows = [
        ["YES", format_val(result.pv_yes, 4), format_val(pm_yes, 4), format_val(result.edge_pv_yes, 4), format_val(result.edge_prob_yes, 4), result.verdict_yes],
        ["NO", format_val(result.pv_no, 4), format_val(pm_no, 4), format_val(result.edge_pv_no, 4), format_val(result.edge_prob_no, 4), result.verdict_no],
    ]
    print(table(edge_rows, ["Side", "Fair PV", "Market", "PV Edge", "Prob Edge", "Verdict"]))
    print()
    
    # Sensitivity
    sens_rows = [
        ["σ - 3%", f"{result.sig_m:.4f}", format_val(result.p_yes_m, 4), format_val(result.pv_yes_m, 4)],
        ["Base", f"{result.sigma:.4f}", format_val(result.p_yes, 4), format_val(result.pv_yes, 4)],
        ["σ + 3%", f"{result.sig_p:.4f}", format_val(result.p_yes_p, 4), format_val(result.pv_yes_p, 4)],
    ]
    print(table(sens_rows, ["Scenario", "σ", "P(YES)", "Fair PV YES"]))
    print()
    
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
