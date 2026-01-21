#!/usr/bin/env python3
"""
Fetch implied volatility for Call and Put options at a specific strike and expiry.
"""
import sys
import yfinance as yf


def get_option_iv(ticker: str, expiry: str, strike: float) -> dict:
    """
    Get spot price and implied volatility for Call and Put.
    
    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        expiry: Expiry date as string "YYYY-MM-DD"
        strike: Strike price
    
    Returns:
        dict with spot, call_iv, put_iv
    """
    stock = yf.Ticker(ticker)
    
    # Get spot price
    spot = stock.info.get("regularMarketPrice") or stock.info.get("currentPrice")
    if spot is None:
        hist = stock.history(period="1d")
        spot = hist["Close"].iloc[-1] if not hist.empty else None
    
    # Get options chain
    chain = stock.option_chain(expiry)
    
    # Find IV at strike
    call_row = chain.calls[chain.calls["strike"] == strike]
    put_row = chain.puts[chain.puts["strike"] == strike]
    
    call_iv = call_row["impliedVolatility"].iloc[0] if not call_row.empty else None
    put_iv = put_row["impliedVolatility"].iloc[0] if not put_row.empty else None
    
    return {
        "spot": spot,
        "call_iv": call_iv,
        "put_iv": put_iv,
    }


def main() -> None:
    print("\n" + "=" * 50)
    print("Options IV Lookup")
    print("=" * 50 + "\n")
    
    ticker = input("Ticker: ").strip().upper()
    expiry = input("Expiry (YYYY-MM-DD): ").strip()
    strike = float(input("Strike: ").strip())
    
    print("\nFetching...")
    
    result = get_option_iv(ticker, expiry, strike)
    
    spot = result['spot']
    call_iv = result['call_iv']
    put_iv = result['put_iv']
    
    print(f"\nSpot:    ${spot:.2f}" if spot else "\nSpot:    N/A")
    print(f"Call IV: {call_iv * 100:.2f}%" if call_iv else "Call IV: N/A")
    print(f"Put IV:  {put_iv * 100:.2f}%" if put_iv else "Put IV:  N/A")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}\n")
        sys.exit(1)
