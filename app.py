#!/usr/bin/env python3
import math
from datetime import datetime, date, timedelta
from typing import Optional

import streamlit as st
import pandas as pd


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
    return math.exp(-r * T) * prob

def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


# ----------------------------
# Time
# ----------------------------

def parse_iso_date(s: str) -> date:
    return datetime.strptime(s.strip(), "%Y-%m-%d").date()

def year_fraction_act365(d0: date, d1: date) -> float:
    days = (d1 - d0).days
    if days <= 0:
        raise ValueError("Expiry must be after valuation date.")
    return days / 365.0


# ----------------------------
# Core
# ----------------------------

def compute_pm_probs(pm_yes: Optional[float], pm_no: Optional[float]) -> dict:
    p_yes_norm = p_no_norm = overround = None
    if pm_yes is not None and pm_no is not None:
        overround = pm_yes + pm_no
        if overround > 0:
            p_yes_norm = clamp01(pm_yes / overround)
            p_no_norm = clamp01(pm_no / overround)
    return {
        "p_yes_raw": pm_yes,
        "p_no_raw": pm_no,
        "p_yes_norm": p_yes_norm,
        "p_no_norm": p_no_norm,
        "overround": overround,
    }

def verdict(edge_pv: Optional[float], edge_prob: Optional[float], side: str) -> str:
    if edge_pv is None or edge_prob is None:
        return "-"
    if edge_pv >= 0.02 and edge_prob >= 0.03:
        return f"BUY {side} (cheap)"
    if edge_pv <= -0.02 and edge_prob <= -0.03:
        return f"AVOID {side} (expensive)"
    return "Neutral"

def format_val(val, decimals=6):
    if val is None:
        return "—"
    return f"{val:.{decimals}f}"


# ----------------------------
# UI
# ----------------------------

st.set_page_config(page_title="Polymarket Pricer", layout="centered")

st.title("Polymarket Pricer")
st.caption("Black-Scholes digital option · Close above strike at expiry")
st.caption("Inputs are decimals, not percentages. Example: 27.81% IV → 0.2781")

st.divider()

today = date.today()
default_expiry = today + timedelta(days=30)

c1, c2 = st.columns(2)
with c1:
    valuation_date = st.date_input("Valuation date", value=today)
with c2:
    expiry_date = st.date_input("Expiry date", value=default_expiry)

c3, c4 = st.columns(2)
with c3:
    S0 = st.number_input("Spot price (S₀)", value=185.50, min_value=0.01, format="%.2f")
with c4:
    K = st.number_input("Strike (K)", value=190.00, min_value=0.01, format="%.2f")

c5, c6 = st.columns(2)
with c5:
    r = st.number_input("Risk-free rate (r)", value=0.0355, min_value=0.0, max_value=1.0, format="%.4f")
with c6:
    q = st.number_input("Dividend yield (q)", value=0.0000, min_value=0.0, max_value=1.0, format="%.2f")

c7, c8 = st.columns(2)
with c7:
    iv_call = st.number_input("Call IV", value=0.2850, min_value=0.0001, max_value=3.0, format="%.4f")
with c8:
    iv_put = st.number_input("Put IV", value=0.2780, min_value=0.0001, max_value=3.0, format="%.4f")

st.subheader("Polymarket prices (optional)")

c9, c10 = st.columns(2)
with c9:
    pm_yes_in = st.text_input("YES price (0–1)", value="0.42")
with c10:
    pm_no_in = st.text_input("NO price (0–1)", value="0.60")

def parse_optional_float(s: str) -> Optional[float]:
    s = s.strip()
    if s == "":
        return None
    x = float(s)
    if not (0.0 <= x <= 1.0):
        raise ValueError("Polymarket prices must be in [0, 1].")
    return x

run = st.button("Price it")

if run:
    try:
        pm_yes = parse_optional_float(pm_yes_in)
        pm_no = parse_optional_float(pm_no_in)

        T = year_fraction_act365(valuation_date, expiry_date)
        sigma = 0.5 * (iv_call + iv_put)

        p_yes = rn_prob_finish_above(S0, K, r, q, sigma, T)
        p_no = 1.0 - p_yes

        pv_yes = pv_cash_or_nothing(p_yes, r, T)
        pv_no = pv_cash_or_nothing(p_no, r, T)

        pm = compute_pm_probs(pm_yes, pm_no)

        edge_prob_yes_raw = (p_yes - pm["p_yes_raw"]) if pm["p_yes_raw"] is not None else None
        edge_prob_no_raw = (p_no - pm["p_no_raw"]) if pm["p_no_raw"] is not None else None

        edge_pv_yes = (pv_yes - pm_yes) if pm_yes is not None else None
        edge_pv_no = (pv_no - pm_no) if pm_no is not None else None

        st.divider()
        
        # Summary
        days = int(round(T * 365))
        st.success(f"**T** = {T:.6f} years ({days} days)  ·  **σ** = {sigma:.6f}")

        # Model output
        st.subheader("Model (risk-neutral)")
        model_df = pd.DataFrame({
            "Metric": ["P(YES) = P(S_T > K)", "P(NO) = 1 − P(YES)", "Fair PV YES", "Fair PV NO"],
            "Value": [f"{p_yes:.6f}", f"{p_no:.6f}", f"{pv_yes:.6f}", f"{pv_no:.6f}"]
        })
        st.table(model_df)

        # Polymarket implied
        if pm_yes is not None and pm_no is not None:
            st.subheader("Polymarket implied")
            pm_df = pd.DataFrame({
                "Metric": ["YES price", "NO price", "Overround", "P(YES) normalized", "P(NO) normalized"],
                "Value": [
                    format_val(pm_yes, 4),
                    format_val(pm_no, 4),
                    format_val(pm["overround"], 4),
                    format_val(pm["p_yes_norm"], 4),
                    format_val(pm["p_no_norm"], 4)
                ]
            })
            st.table(pm_df)

            # Edges
            st.subheader("Edges")
            yes_v = verdict(edge_pv_yes, edge_prob_yes_raw, "YES")
            no_v = verdict(edge_pv_no, edge_prob_no_raw, "NO")
            
            edge_df = pd.DataFrame({
                "Side": ["YES", "NO"],
                "Fair PV": [f"{pv_yes:.4f}", f"{pv_no:.4f}"],
                "Market": [f"{pm_yes:.4f}", f"{pm_no:.4f}"],
                "PV Edge": [format_val(edge_pv_yes, 4), format_val(edge_pv_no, 4)],
                "Prob Edge": [format_val(edge_prob_yes_raw, 4), format_val(edge_prob_no_raw, 4)],
                "Verdict": [yes_v, no_v]
            })
            st.table(edge_df)

        # Sensitivity
        st.subheader("Sensitivity (σ ± 0.03)")
        bump = 0.03
        sig_m = max(1e-6, sigma - bump)
        sig_p = sigma + bump
        p_yes_m = rn_prob_finish_above(S0, K, r, q, sig_m, T)
        p_yes_p = rn_prob_finish_above(S0, K, r, q, sig_p, T)
        pv_yes_m = pv_cash_or_nothing(p_yes_m, r, T)
        pv_yes_p = pv_cash_or_nothing(p_yes_p, r, T)
        
        sens_df = pd.DataFrame({
            "Scenario": ["σ − 0.03", "Base", "σ + 0.03"],
            "σ": [f"{sig_m:.4f}", f"{sigma:.4f}", f"{sig_p:.4f}"],
            "P(YES)": [f"{p_yes_m:.4f}", f"{p_yes:.4f}", f"{p_yes_p:.4f}"],
            "Fair PV YES": [f"{pv_yes_m:.4f}", f"{pv_yes:.4f}", f"{pv_yes_p:.4f}"]
        })
        st.table(sens_df)

        if sigma > 1.5:
            st.warning("Sigma is very high. Did you enter percentages instead of decimals?")

    except Exception as e:
        st.error(f"Error: {e}")
