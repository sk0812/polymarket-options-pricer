#!/usr/bin/env python3
"""Streamlit UI for Polymarket Pricer."""
from datetime import date

import streamlit as st
import pandas as pd

from model import price_digital, parse_pm_price, format_val


st.set_page_config(page_title="Polymarket Pricer", layout="centered")

st.title("Polymarket Pricer")
st.caption("Black-Scholes digital option · Close above strike at expiry")

st.divider()

# --- Inputs ---

today = date.today()

c1, c2 = st.columns(2)
with c1:
    valuation_date = st.date_input("Valuation date", value=today)
with c2:
    expiry_date = st.date_input("Expiry date", value=None)

c3, c4 = st.columns(2)
with c3:
    S0 = st.number_input("Spot price (S₀)", value=None, min_value=0.01, format="%.2f", placeholder="Enter spot price")
with c4:
    K = st.number_input("Strike (K)", value=None, min_value=0.01, format="%.2f", placeholder="Enter strike")

c5, c6 = st.columns(2)
with c5:
    r = st.number_input("Risk-free rate (r)", value=0.0355, min_value=0.0, max_value=1.0, format="%.4f")
with c6:
    q = st.number_input("Dividend yield (q)", value=0.0, min_value=0.0, max_value=1.0, format="%.4f")

c7, c8 = st.columns(2)
with c7:
    iv_call_pct = st.number_input("Call IV (%)", value=None, min_value=0.01, max_value=300.0, format="%.2f", placeholder="Enter call IV")
with c8:
    iv_put_pct = st.number_input("Put IV (%)", value=None, min_value=0.01, max_value=300.0, format="%.2f", placeholder="Enter put IV")

st.subheader("Polymarket prices")

c9, c10 = st.columns(2)
with c9:
    pm_yes_in = st.text_input("YES price (0–1)", value="", placeholder="Enter YES price")
with c10:
    pm_no_in = st.text_input("NO price (0–1)", value="", placeholder="Enter NO price")

run = st.button("Price it")

# --- Output ---

if run:
    try:
        # Validate required fields
        if expiry_date is None:
            st.error("Expiry date is required.")
        elif S0 is None:
            st.error("Spot price is required.")
        elif K is None:
            st.error("Strike is required.")
        elif iv_call_pct is None:
            st.error("Call IV is required.")
        elif iv_put_pct is None:
            st.error("Put IV is required.")
        elif pm_yes_in.strip() == "":
            st.error("YES price is required.")
        elif pm_no_in.strip() == "":
            st.error("NO price is required.")
        else:
            pm_yes = parse_pm_price(pm_yes_in)
            pm_no = parse_pm_price(pm_no_in)

            result = price_digital(
                valuation_date=valuation_date,
                expiry_date=expiry_date,
                S0=S0, K=K, r=r, q=q,
                iv_call_pct=iv_call_pct,
                iv_put_pct=iv_put_pct,
                pm_yes=pm_yes,
                pm_no=pm_no,
            )

            st.divider()
            
            # Summary
            st.success(f"**T** = {result.T:.6f} years ({result.days} days)  ·  **σ** = {result.sigma:.6f}")

            # Model output
            st.subheader("Model (risk-neutral)")
            model_df = pd.DataFrame({
                "Metric": ["P(YES) = P(S_T > K)", "P(NO) = 1 − P(YES)", "Fair PV YES", "Fair PV NO"],
                "Value": [f"{result.p_yes:.6f}", f"{result.p_no:.6f}", f"{result.pv_yes:.6f}", f"{result.pv_no:.6f}"]
            })
            st.table(model_df)

            # Polymarket implied
            st.subheader("Polymarket implied")
            pm_df = pd.DataFrame({
                "Metric": ["YES price", "NO price", "Overround", "P(YES) normalized", "P(NO) normalized"],
                "Value": [
                    format_val(pm_yes, 4),
                    format_val(pm_no, 4),
                    format_val(result.pm["overround"], 4),
                    format_val(result.pm["p_yes_norm"], 4),
                    format_val(result.pm["p_no_norm"], 4)
                ]
            })
            st.table(pm_df)

            # Edges
            st.subheader("Edges")
            edge_df = pd.DataFrame({
                "Side": ["YES", "NO"],
                "Fair PV": [f"{result.pv_yes:.4f}", f"{result.pv_no:.4f}"],
                "Market": [f"{pm_yes:.4f}", f"{pm_no:.4f}"],
                "PV Edge": [format_val(result.edge_pv_yes, 4), format_val(result.edge_pv_no, 4)],
                "Prob Edge": [format_val(result.edge_prob_yes, 4), format_val(result.edge_prob_no, 4)],
                "Verdict": [result.verdict_yes, result.verdict_no]
            })
            st.table(edge_df)

            # Sensitivity
            st.subheader("Sensitivity (σ ± 3%)")
            sens_df = pd.DataFrame({
                "Scenario": ["σ − 3%", "Base", "σ + 3%"],
                "σ": [f"{result.sig_m:.4f}", f"{result.sigma:.4f}", f"{result.sig_p:.4f}"],
                "P(YES)": [f"{result.p_yes_m:.4f}", f"{result.p_yes:.4f}", f"{result.p_yes_p:.4f}"],
                "Fair PV YES": [f"{result.pv_yes_m:.4f}", f"{result.pv_yes:.4f}", f"{result.pv_yes_p:.4f}"]
            })
            st.table(sens_df)

    except Exception as e:
        st.error(f"Error: {e}")
