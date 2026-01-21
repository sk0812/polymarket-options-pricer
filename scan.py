#!/usr/bin/env python3
"""
Combined scanner: Polymarket prices + Options IV + Pricing Model
"""
import sys
from datetime import date

from pm_prices import fetch_ladder, LadderRow
from get_iv import get_option_iv
from model import price_digital, parse_iso_date


def table(headers, rows):
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))
    
    def line():
        return "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    
    def row(vals):
        return "| " + " | ".join(vals[i].rjust(widths[i]) for i in range(len(vals))) + " |"
    
    out = [line(), row(headers), line()]
    for r in rows:
        out.append(row(r))
    out.append(line())
    return "\n".join(out)


def main():
    print("\n" + "=" * 60)
    print("  Polymarket Ladder Scanner")
    print("=" * 60 + "\n")
    
    # Inputs
    pm_url = input("Polymarket event URL: ").strip()
    ticker = input("Ticker: ").strip().upper()
    expiry = input("Expiry date (YYYY-MM-DD): ").strip()
    r = input("Risk-free rate [0.0355]: ").strip()
    r = float(r) if r else 0.0355
    q = input("Dividend yield [0.0]: ").strip()
    q = float(q) if q else 0.0
    
    valuation_date = date.today()
    expiry_date = parse_iso_date(expiry)
    
    # Fetch spot from first IV lookup
    print(f"\nFetching data...")
    
    # Fetch PM ladder
    pm_ladder = fetch_ladder(pm_url)
    if not pm_ladder:
        print("Error: No strikes found")
        sys.exit(1)
    print(f"Found {len(pm_ladder)} strikes from Polymarket")
    
    # Get spot price from first strike lookup
    first_strike = pm_ladder[0].strike
    iv_data = get_option_iv(ticker, expiry, first_strike)
    spot = iv_data["spot"]
    if spot is None:
        print("Error: Could not fetch spot price")
        sys.exit(1)
    print(f"Spot: ${spot:.2f}")
    
    # Process each strike
    rows = []
    for pm in pm_ladder:
        # Get IV for this strike
        iv_data = get_option_iv(ticker, expiry, pm.strike)
        call_iv = iv_data["call_iv"]
        put_iv = iv_data["put_iv"]
        
        # Use ask prices (what you'd pay)
        pm_yes = pm.yes.ask
        pm_no = pm.no.ask
        
        if call_iv is None or put_iv is None:
            rows.append([
                f"{pm.strike:.0f}",
                f"{pm_yes:.2f}",
                f"{pm_no:.2f}",
                "N/A", "N/A", "N/A", "N/A"
            ])
            continue
        
        try:
            result = price_digital(
                valuation_date=valuation_date,
                expiry_date=expiry_date,
                S0=spot,
                K=pm.strike,
                r=r,
                q=q,
                iv_call_pct=call_iv * 100,
                iv_put_pct=put_iv * 100,
                pm_yes=pm_yes,
                pm_no=pm_no,
            )
            
            rows.append([
                f"{pm.strike:.0f}",
                f"{pm_yes:.2f}",
                f"{pm_no:.2f}",
                f"{result.pv_yes:.2f}",
                f"{result.pv_no:.2f}",
                f"{abs(result.edge_pv_yes):.3f}",
                f"{abs(result.edge_pv_no):.3f}",
                result.verdict_yes,
            ])
        except Exception as e:
            rows.append([
                f"{pm.strike:.0f}",
                f"{pm_yes:.2f}",
                f"{pm_no:.2f}",
                "ERR", "ERR", "ERR", "ERR", str(e)[:20]
            ])
    
    # Output
    print("\n" + "=" * 60)
    print(f"  {ticker} | Spot: ${spot:.2f} | Expiry: {expiry}")
    print("=" * 60 + "\n")
    
    print(table(
        ["Strike", "PM YES", "PM NO", "Fair YES", "Fair NO", "Edge YES", "Edge NO", "Verdict"],
        rows
    ))
    
    # Summary
    print("\n" + "-" * 60)
    buys = [r for r in rows if "BUY" in r[7]]
    if buys:
        print("Opportunities:")
        for row in buys:
            print(f"  Strike {row[0]}: {row[7]} (Edge YES: {row[5]}, Edge NO: {row[6]})")
    else:
        print("No clear opportunities found.")
    
    print("\nDone.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)
