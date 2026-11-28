"""
sources/stocks.py: gets prices and headlines for your watchlist.

Uses yfinance, a free library that reads Yahoo Finance. It breaks now
and then, so every step is wrapped in try/except: a failure drops that
part and the morning message still goes out.

Each quote is a plain dict:
  {"ticker": "NVDA", "price": 150.49, "change_pct": 0.8,
   "headlines": ["Nvidia unveils ...", ...]}
"""

import yfinance


def _get_headlines(ticker_obj, limit=3):
    """Return up to `limit` recent news titles, or [] if news isn't available."""
    try:
        titles = []
        for item in ticker_obj.news[:limit]:
            # Yahoo has changed this format before: newer versions nest the
            # title under "content", older ones put it at the top level.
            content = item.get("content", item)
            title = content.get("title")
            if title:
                titles.append(title)
        return titles
    except Exception:
        return []


def get_quotes(tickers):
    """Get the latest price and daily % change for each ticker."""
    quotes = []
    for ticker in tickers:
        try:
            ticker_obj = yfinance.Ticker(ticker)
            # The last 5 days of daily prices. 5 instead of 2 so weekends
            # and holidays still leave at least two trading days.
            closes = ticker_obj.history(period="5d")["Close"]
            if len(closes) < 2:
                raise ValueError("not enough price data")
            price = float(closes.iloc[-1])
            previous = float(closes.iloc[-2])
            quotes.append({
                "ticker": ticker,
                "price": price,
                "change_pct": (price / previous - 1) * 100,
                "headlines": _get_headlines(ticker_obj),
            })
        except Exception as error:
            print(f"Warning: couldn't get stock data for {ticker}: {error}")
    return quotes
