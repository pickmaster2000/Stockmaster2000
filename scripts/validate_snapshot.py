#!/usr/bin/env python3
"""Fail automated refreshes before publishing empty, malformed, or implausible snapshots."""
import json,math,sys
from datetime import datetime,timezone
from pathlib import Path

from update_market import ETF_DATA_VERSION, ETF_FEE_FILE, ETF_GROUPS, rank_etfs

def check_etfs(snapshot):
    rows = snapshot["etfs"]
    expected = {ticker: category for category, symbols in ETF_GROUPS.items()
                for ticker in symbols.split()}
    fees = json.loads(ETF_FEE_FILE.read_text())["funds"]
    if len(rows) != len(expected) or set(fees) != set(expected):
        raise ValueError("ETF universe or fee registry is incomplete")
    if snapshot.get("etf_data_version") != ETF_DATA_VERSION:
        raise ValueError("ETF methodology version is missing or outdated")
    session = next(index["as_of"] for index in snapshot["indices"] if index["ticker"] == "^GSPC")
    observed = {row["ticker"]: row["category"] for row in rows}
    if observed != expected:
        raise ValueError("ETF symbols or categories do not match the tracked universe")
    for row in rows:
        ticker = row["ticker"]
        if row["as_of"] != session:
            raise ValueError(f"{ticker}: ETF quote is from a different market session")
        if row["expense_ratio"] != fees[ticker]["expense_pct"] / 100:
            raise ValueError(f"{ticker}: expense ratio does not match the fund registry")
        bounds = {
            "price": (0.01, math.inf), "expense_ratio": (0, .05),
            "distribution_yield": (0, 1), "return_pct": (-100, math.inf),
            "volatility_pct": (0, math.inf), "max_drawdown_pct": (-100, 0),
            "pullback_pct": (0, 100), "trend_pct": (-100, math.inf),
            "risk_adjusted": (-math.inf, math.inf),
        }
        for key, (low, high) in bounds.items():
            value = row[key]
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"{ticker}: invalid {key}")
    for expected_row, row in zip(rank_etfs([row.copy() for row in rows]), rows):
        for key in ("score", "entry_score", "coverage", "qualified"):
            if row[key] != expected_row[key]:
                raise ValueError(f"{row['ticker']}: inconsistent {key}")
    return len(rows)


def check_snapshot(path,minimum=75):
    d=json.loads(Path(path).read_text())
    stamp=datetime.fromisoformat(d["updated_at"].replace("Z","+00:00"))
    if stamp.tzinfo is None:raise ValueError("Timestamp must have timezone")
    age=(datetime.now(timezone.utc)-stamp).total_seconds()
    if not (-600<age<10800):raise ValueError(f"Unexpected snapshot age {age/3600:.1f}h")
    stocks=d.get("stocks",[])
    if len(stocks)<minimum:raise ValueError(f"Only {len(stocks)} stocks; expected at least {minimum}")
    symbols=set()
    for s in stocks:
        ticker=s["ticker"]
        if ticker in symbols:raise ValueError("Duplicate ticker "+ticker)
        symbols.add(ticker)
        price=s.get("price")
        if not isinstance(price,(float,int)) or not math.isfinite(price) or price<=0:raise ValueError("Invalid price "+ticker)
        for key,val in s.get("scores",{}).items():
            if not isinstance(val,(float,int)) or not 0<=val<=100:raise ValueError(f"Invalid {key} score for {ticker}")
        risk=s.get("risk_score")
        if risk is None or not 0<=risk<=100:raise ValueError("Invalid risk for "+ticker)
    indices=d.get("indices",[])
    if len(indices)<4:raise ValueError("Too few indices: "+str(len(indices)))
    vix=d.get("market",{}).get("vix")
    if isinstance(vix,dict) and not (0<float(vix["value"])<150):raise ValueError("Invalid VIX")
    etf_count = check_etfs(d)
    print(f"Validated {len(stocks)} stocks, {etf_count} ETFs and {len(indices)} indices; VIX: {vix}")
if __name__=="__main__":
    check_snapshot(sys.argv[1] if len(sys.argv)>1 else "data/latest.json")
