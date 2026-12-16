#!/usr/bin/env python3
"""Daily, best-effort public market snapshot. No paid API keys."""
import json, math, os, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import yfinance as yf
import pandas as pd

from stock_news import screen_candidates, screen_etfs, screen_sec

SYMBOLS = """AAPL MSFT NVDA AMZN GOOGL META BRK-B AVGO TSLA JPM V UNH XOM MA COST HD PG JNJ ABBV WMT NFLX ORCL CRM AMD ADBE BAC KO PEP CVX MRK CSCO IBM GE CAT MCD DIS TMO ABT TXN QCOM AMGN INTU NOW UBER PLTR PANW CRWD MU LRCX AMAT KLAC ADP SBUX NKE LOW DE GS MS SCHW BLK SPGI ICE CME USB PFE GILD BMY MDT HON UPS RTX LMT NOC BA COP SLB EOG OXY SO DUK NEE AEP ED WM RSG LIN APD SHW ECL TGT CVS C VS PYPL XYZ COIN HOOD ROKU SHOP SNOW DDOG NET MDB SOFI RIVN LCID IONQ RKLB ASTS OKLO SMR HIMS CELH CAVA DUOL AFRM""".split()
INDICES={"S&P 500":"^GSPC","Nasdaq Composite":"^IXIC","Dow Jones":"^DJI","Russell 2000":"^RUT","RSP (Equal Weight S&P 500)":"RSP","VTI (Total US Market)":"VTI"}
def number(v):
    try:
        f=float(v)
        return f if math.isfinite(f) else None
    except (ValueError,TypeError): return None
def clamp(v): return max(0,min(100,round(v)))
def grade(v,low,high): return 50 if v is None else clamp(100*(v-low)/(high-low))
def inverse(v,low,high): return 50 if v is None else 100-grade(v,low,high)
def safe_info(t):
    try: return t.info or {}
    except Exception as e:
        print("Info unavailable",t.ticker,str(e)[:120]);return {}
def score(i):
    pe=number(i.get("trailingPE")); forward=number(i.get("forwardPE"))
    pb=number(i.get("priceToBook")); roe=number(i.get("returnOnEquity"))
    margin=number(i.get("profitMargins")); revenue=number(i.get("revenueGrowth"))
    earnings=number(i.get("earningsGrowth")); yield_=number(i.get("dividendYield"))
    payout=number(i.get("payoutRatio")); debt=number(i.get("debtToEquity"))
    cap=number(i.get("marketCap")); fcf=number(i.get("freeCashflow"))
    # Yahoo Finance may return yield as a fraction or in percentage units.
    dividend_rate=number(i.get("dividendRate"))
    current_price=number(i.get("currentPrice"))
    if dividend_rate is not None and current_price and current_price>0:
        yield_=dividend_rate/current_price
    elif yield_ is not None and yield_>=0.10:
        yield_/=100
    if yield_ is not None and not (0<=yield_<=0.25):
        yield_=None
    value=clamp(.35*inverse(forward or pe,8,40)+.20*inverse(pb,1,12)+.20*grade(roe,0,.3)+.15*grade(margin,0,.25)+.10*inverse(debt,0,250))
    growth=clamp(.40*grade(revenue,-.05,.35)+.35*grade(earnings,-.1,.5)+.15*grade(margin,-.05,.25)+.10*grade(roe,0,.3))
    income=clamp(.45*grade(yield_,0,.07)+.30*inverse(payout,0.3,1.2)+.15*grade(fcf,0,10000000000)+.10*inverse(debt,0,250))
    if yield_ is None or yield_<=0: income=0
    elif yield_<.01: income=min(income,30)
    speculative=clamp(.35*grade(revenue,0,.65)+.25*grade(earnings,-.3,.8)+.20*inverse(cap,1e9,50e9)+.20*grade(margin,-.5,.2))
    risk=clamp(.4*grade(debt,0,300)+.25*inverse(margin,-.3,.25)+.2*inverse(cap,5e8,200e9)+.15*grade(payout,.3,1.5))
    coverage=sum(v is not None for v in (pe,forward,pb,roe,margin,revenue,earnings,yield_,payout,debt,cap,fcf))
    return dict(scores=dict(value=value,growth=growth,income=income,speculative=speculative),risk_score=risk,coverage=coverage,metrics=dict(pe=pe,forward_pe=forward,pb=pb,roe=roe,margin=margin,revenue_growth=revenue,earnings_growth=earnings,dividend_yield=yield_,payout=payout,market_cap=cap))
def history(t,period="1y",*,auto_adjust=True):
    try:
        h=t.history(period=period,auto_adjust=auto_adjust)
        return h if h is not None and not h.empty else None
    except Exception as e:
        print("History unavailable",t.ticker,str(e)[:120]);return None
def buying_opportunity(closes, fundamentals):
    """Conservative, explainable watchlist flag; not a purchase recommendation."""
    c=closes.dropna()
    if len(c)<200: return {"score":None,"label":"Insufficient history","reasons":["At least 200 daily closes required"]}
    price=float(c.iloc[-1])
    ma50=float(c.tail(50).mean()); ma200=float(c.tail(200).mean())
    delta=c.diff()
    up=delta.clip(lower=0).tail(14).mean()
    down=(-delta.clip(upper=0)).tail(14).mean()
    rsi=100 if down==0 else 100-100/(1+up/down)
    high=float(c.max())
    drawdown=100*(price/high-1)
    pe=fundamentals["metrics"]["forward_pe"] or fundamentals["metrics"]["pe"]
    quality=max(fundamentals["scores"]["value"],fundamentals["scores"]["growth"])
    risk=fundamentals["risk_score"]
    # Reward reasonable valuation, moderate pullback and recovering trend.
    valuation=inverse(pe,12,40)
    pullback=grade(-drawdown,3,22)
    momentum=grade(rsi,30,65)
    trend=100 if price>=ma50 and ma50>=ma200 else 65 if price>=ma50 else 30
    result=clamp(.30*quality+.25*valuation+.20*pullback+.15*momentum+.10*trend)
    reasons=[f"RSI(14): {rsi:.0f}",f"{-drawdown:.1f}% below one-year closing high",f"Forward/trailing P/E: {pe:.1f}" if pe else "P/E unavailable", "Above 50-day average" if price>=ma50 else "Below 50-day average"]
    # Explicit guardrails: no buy-opportunity label for weak fundamentals, high risk or missing valuation.
    qualified=quality>=65 and risk<65 and pe is not None and pe>0 and result>=70 and rsi>=35 and price>=ma50
    label="Potential Buying Opportunity" if qualified else "Worth Watching" if result>=60 and quality>=55 and risk<65 else "Wait / Higher Risk"
    if risk>=65: reasons.append("Elevated model risk")
    if pe is None or pe<=0: reasons.append("Valuation evidence incomplete")
    return {"score":result,"label":label,"reasons":reasons,"rsi":round(rsi,1),"drawdown_pct":round(drawdown,2)}


ETF_GROUPS = {
 "Broad Market":"VOO VTI SPY RSP ITOT SCHB IVV",
 "Growth":"QQQM QQQ VUG SCHG IWF MGK",
 "Value":"VTV SCHV VBR IWD IWN",
 "Dividend":"SCHD VYM DGRO VIG HDV SDY",
 "Monthly Income":"JEPI JEPQ SPYI QYLD XYLD DIVO",
 "Sector":"XLK XLE XLF XLV XLI XLY XLP XLU XLB XLRE XLC",
 "Emerging Technology":"SMH SOXX BOTZ ROBO AIQ",
 "International":"VXUS VEA VWO IXUS EFA EEM",
 "Fixed Income":"SGOV BIL SHY IEF TLT BND AGG VGIT TIP LQD HYG"
}
ETF_FEE_FILE = Path(__file__).resolve().parents[1] / "data" / "etf_fees.json"
ETF_DATA_VERSION = 2


def etf_metrics(ticker, category, name, prices, cash_events, expense, session):
    """Calculate metrics using split-adjusted prices and per-share cash."""
    if not prices.index.is_unique or not cash_events.index.is_unique:
        raise ValueError(f"{ticker}: duplicate dates")
    prices = prices.sort_index().loc[:session, ["Close", "Adj Close"]].dropna()
    if prices.empty or prices.index[-1] != session:
        raise ValueError(f"{ticker}: missing closing price for {session.date()}")
    cutoff = session - pd.DateOffset(years=1)
    baseline = prices.loc[:cutoff].tail(1)
    window = prices.loc[prices.index > cutoff]
    if baseline.empty or (cutoff - baseline.index[0]).days > 7 or len(window) < 200:
        raise ValueError(f"{ticker}: incomplete one-year price history")
    prices = pd.concat([baseline, window])
    if not prices.map(lambda value: math.isfinite(value) and value > 0).all().all():
        raise ValueError(f"{ticker}: invalid price history")
    cash = cash_events.loc[(cash_events.index > cutoff) & (cash_events.index <= session)]
    if not cash.map(lambda value: math.isfinite(value) and value >= 0).all():
        raise ValueError(f"{ticker}: invalid cash distribution")
    close = prices["Close"]
    adjusted = prices["Adj Close"]
    volatility = float(adjusted.pct_change().dropna().std() * math.sqrt(252))
    total_return = float(adjusted.iloc[-1] / adjusted.iloc[0] - 1)
    return dict(
        ticker=ticker, category=category, name=name, as_of=str(session.date()),
        price=round(float(close.iloc[-1]), 2), expense_ratio=expense,
        distribution_yield=float(cash.sum() / close.iloc[-1]),
        return_pct=round(100 * total_return, 2),
        volatility_pct=round(100 * volatility, 2),
        max_drawdown_pct=round(100 * float((adjusted / adjusted.cummax() - 1).min()), 2),
        pullback_pct=round(100 * float(1 - close.iloc[-1] / close.max()), 2),
        trend_pct=round(100 * float(close.iloc[-1] / close.tail(50).mean() - 1), 2),
        risk_adjusted=total_return / max(volatility, .005),
    )


def etf_rows(session):
    fees = json.loads(ETF_FEE_FILE.read_text())["funds"]
    rows = []
    for category, symbols in ETF_GROUPS.items():
        for ticker in symbols.split():
            t = yf.Ticker(ticker)
            start = (session - pd.DateOffset(years=2)).date().isoformat()
            end = (session + pd.Timedelta(days=1)).date().isoformat()
            for attempt in range(3):
                try:
                    if attempt == 0:
                        prices = t.history(period="2y", auto_adjust=False, actions=True)
                    elif attempt == 1:
                        prices = t.history(start=start, end=end, interval="1d", auto_adjust=False, actions=True)
                    else:
                        prices = yf.download(ticker, start=start, end=end, interval="1d",
                                             auto_adjust=False, actions=True, threads=False,
                                             progress=False, multi_level_index=False)
                    prices.index = prices.index.tz_localize(None).normalize()
                    print("ETF history", ticker, "attempt", attempt+1, "last date",
                          prices.index.max(), "expected", session, flush=True)
                    if session in prices.index:
                        print("ETF session values", ticker, prices.loc[session].to_dict(), flush=True)
                    # A second adjusted-price request can supply a missing adjusted close
                    # without assuming it equals the unadjusted close.
                    if session in prices.index and prices.loc[session, ["Close", "Adj Close"]].isna().any():
                        for adjusted in (False, True):
                            column = "Adj Close" if adjusted else "Close"
                            if pd.isna(prices.loc[session, column]):
                                alternate = t.history(start=start, end=end, interval="1d",
                                                      auto_adjust=adjusted, actions=True)
                                alternate.index = alternate.index.tz_localize(None).normalize()
                                if session in alternate.index and "Close" in alternate:
                                    value = alternate.loc[session, "Close"]
                                    if pd.notna(value) and math.isfinite(float(value)) and value > 0:
                                        prices.loc[session, column] = value
                    if session in prices.index and prices.loc[session, ["Close", "Adj Close"]].isna().any():
                        # Use regular-session quote only when corroborated by the final
                        # regular-session minute bar. Never use an after-hours quote.
                        info = safe_info(t)
                        quote = number(info.get("regularMarketPrice"))
                        stamp = number(info.get("regularMarketTime"))
                        if stamp is not None and stamp > 1e12:
                            stamp /= 1000
                        qt = datetime.fromtimestamp(stamp, ZoneInfo("America/New_York")) if stamp else None
                        row = prices.loc[session]
                        if (quote is not None and qt and qt.date() == session.date()
                            and (qt.hour, qt.minute) >= (15, 59)
                            and (qt.hour, qt.minute) <= (16, 15)
                            and row["Low"] <= quote <= row["High"]):
                            intraday = t.history(start=session.date().isoformat(), end=end,
                                                 interval="1m", auto_adjust=False, prepost=False)
                            if not intraday.empty and intraday.index.tz is not None:
                                intraday.index = intraday.index.tz_convert("America/New_York")
                                bars = intraday.loc[intraday.index.date == session.date()].between_time("15:59", "15:59")
                                last = number(bars["Close"].iloc[-1]) if not bars.empty else None
                                if last is not None and abs(last-quote) <= .01:
                                    # Latest session has no subsequent distribution adjustment.
                                    # Require previous valid adjusted history and no later events.
                                    prior = prices.loc[prices.index < session, ["Close", "Adj Close"]].dropna()
                                    if not prior.empty and prices.index.max() == session:
                                        existing = number(row["Close"])
                                        if existing is None or abs(existing-quote) <= .01:
                                            prices.loc[session, "Close"] = quote
                                            if pd.isna(row["Adj Close"]):
                                                prices.loc[session, "Adj Close"] = quote
                                            print("ETF corroborated quote fallback", ticker, quote, qt, flush=True)
                    if session not in prices.index or prices.loc[session, ["Close", "Adj Close"]].isna().any():
                        raise ValueError(f"{ticker}: missing closing price for {session.date()}")
                    if "Dividends" not in prices:
                        raise ValueError(f"{ticker}: missing distribution history")
                    break
                except Exception as exc:
                    print("ETF history retry", ticker, attempt+1, repr(exc), flush=True)
                    if attempt == 2:
                        raise
                    time.sleep(5 * (attempt + 1))
                    t = yf.Ticker(ticker)
            # Yahoo's dividend events are reported on a split-adjusted share basis.
            dividends = prices["Dividends"]
            if "Capital Gains" in prices:
                dividends = dividends + prices["Capital Gains"]
            fee = fees[ticker]
            rows.append(etf_metrics(ticker, category, fee["name"], prices, dividends,
                                    fee["expense_pct"] / 100, session))
    return rank_etfs(rows)


def rank_etfs(rows):
    # Peer-relative ranks; do not compare bonds against equity funds.
    for category in ETF_GROUPS:
        peers=[r for r in rows if r["category"]==category]
        def rank(r,key,lower=False):
            v=r[key]
            if v is None: return None
            values=[p[key] for p in peers if p[key] is not None]
            if len(values)<2: return 50
            return 100*(sum((x>v if lower else x<v) for x in values)+.5*(values.count(v)-1))/(len(values)-1)
        for r in peers:
            factors=[(rank(r,"risk_adjusted"),35),(rank(r,"expense_ratio",True),20),(rank(r,"trend_pct"),20),(rank(r,"volatility_pct",True),15),(rank(r,"max_drawdown_pct"),10)]
            if category in ("Dividend","Monthly Income","Fixed Income"):
                factors=[(rank(r,"risk_adjusted"),25),(rank(r,"expense_ratio",True),15),(rank(r,"distribution_yield"),25),(rank(r,"volatility_pct",True),20),(rank(r,"max_drawdown_pct"),15)]
            valid=[(v,w) for v,w in factors if v is not None]
            r["score"]=clamp(sum(v*w for v,w in valid)/sum(w for v,w in valid))
            r["coverage"]=len(valid)
            r["entry_score"]=None if category=="Fixed Income" else clamp(.5*r["score"]+.25*grade(r["pullback_pct"],2,15)+.25*grade(r["trend_pct"],-5,5))
            r["qualified"]=r["entry_score"] is not None and r["entry_score"]>=70 and r["score"]>=65 and r["trend_pct"]>=0 and r["coverage"]>=4 and r["expense_ratio"] is not None and len(peers)>=3
    return rows


def selection_performance():
    # Evaluate archived signals using next available session close, never signal-day close.
    from datetime import date, timedelta
    archive=Path("data/history")
    cohorts=[]
    for path in sorted(archive.glob("*.json")):
        try:
            old=json.loads(path.read_text())
            day=date.fromisoformat(path.stem)
            if day.weekday()!=4: continue
            for kind,items in (("Stock",old.get("stocks",[])),("ETF",old.get("etfs",[]) if old.get("etf_data_version")==ETF_DATA_VERSION else [])):
                eligible=[x for x in items if (x.get("opportunity",{}).get("label")=="Potential Buying Opportunity" if kind=="Stock" else x.get("qualified",False))]
                eligible.sort(key=lambda x: x.get("opportunity",{}).get("score",0) if kind=="Stock" else x.get("entry_score",0),reverse=True)
                for x in eligible[:10]: cohorts.append((day,kind,x["ticker"]))
        except Exception as e: print("Archive skipped",path,str(e)[:100])
    cache={}
    def series(ticker):
        if ticker not in cache:
            h=history(yf.Ticker(ticker),"2y")
            cache[ticker]=None if h is None else h["Close"].dropna()
        return cache[ticker]
    results=[]
    for kind in ("Stock","ETF"):
        for horizon in (30,90,180,365):
            returns=[];bench=[]
            for day,k,ticker in cohorts:
                if k!=kind or (datetime.now(timezone.utc).date()-day).days<horizon+1: continue
                try:
                    a=series(ticker); b=series("SPY")
                    if a is None or b is None: continue
                    common=a.index.intersection(b.index)
                    starts=[d for d in common if d.date()>day]
                    if not starts: continue
                    start=starts[0]; target=start.date()+timedelta(days=horizon)
                    ends=[d for d in common if d.date()>=target]
                    if not ends: continue
                    end=ends[0]
                    returns.append(100*(float(a.loc[end])/float(a.loc[start])-1))
                    bench.append(100*(float(b.loc[end])/float(b.loc[start])-1))
                except Exception as e: print("Performance unavailable",ticker,str(e)[:100])
            n=len(returns)
            results.append(dict(kind=kind,days=horizon,count=n,average=round(sum(returns)/n,2) if n else None,benchmark=round(sum(bench)/n,2) if n else None,win_rate=round(100*sum(x>y for x,y in zip(returns,bench))/n,1) if n else None))
    return results

def main():
    out={"mode":"live","updated_at":datetime.now(timezone.utc).isoformat(),"source":"Yahoo Finance via yfinance (unofficial; delayed, missing, or revised data possible)","stocks":[],"indices":[],"market":{}}
    for j,sym in enumerate(SYMBOLS):
        try:
            t=yf.Ticker(sym);i=safe_info(t)
            h=history(t,"1y")
            if not i or h is None: continue
            q=score(i)
            if q["coverage"]<5: continue
            closes=h["Close"].dropna()
            if closes.empty: continue
            last=number(closes.iloc[-1]);ma50=number(closes.tail(50).mean());ma200=number(closes.tail(200).mean()) if len(closes)>=200 else None
            entry=clamp(50+(15 if ma50 and last>ma50 else -15)+(15 if ma200 and last>ma200 else -10))
            opportunity=buying_opportunity(closes,q)
            out["stocks"].append(dict(opportunity=opportunity,ticker=sym,name=i.get("shortName") or sym,sector=i.get("sector") or "Unknown",price=last,as_of=str(closes.index[-1].date()),scores=q["scores"],risk_score=q["risk_score"],risk=("High" if q["risk_score"]>=65 else "Moderate" if q["risk_score"]>=35 else "Lower"),entry_score=entry,coverage=q["coverage"],metrics=q["metrics"],status="Delayed public feed"))
        except Exception as e: print("Skipped",sym,str(e)[:120])
        if j%20==0: print("Processed",j+1,"of",len(SYMBOLS))
    for name,sym in INDICES.items():
        try:
            h=history(yf.Ticker(sym),"1y",auto_adjust=False)
            if h is None: continue
            c=h["Close"].dropna()
            if c.empty: continue
            peak=number(c.max());last=number(c.iloc[-1])
            out["indices"].append(dict(name=name,ticker=sym,close=last,peak=peak,drawdown_pct=round((last/peak-1)*100,2),levels={str(p):round(peak*(1-p/100),2) for p in (5,10,15,20)},as_of=str(c.index[-1].date()),basis="Highest daily close within past 1 year"))
        except Exception as e: print("Index skipped",sym,str(e)[:120])
    sp=next((i for i in out["indices"] if i["ticker"]=="^GSPC"),None)
    vix=None
    try:
        vh=history(yf.Ticker("^VIX"),"5d")
        if vh is not None:
            vc=vh["Close"].dropna()
            if not vc.empty:
                vv=number(vc.iloc[-1])
                if vv is not None and 0<vv<150:
                    vix={"value":round(vv,2),"as_of":str(vc.index[-1].date()),"interpretation":"Low volatility expectations" if vv<15 else "Moderate volatility expectations" if vv<25 else "Elevated volatility expectations" if vv<35 else "Very elevated volatility expectations"}
    except Exception as e: print("VIX unavailable",str(e)[:120])
    out["market"]={"vix":vix,"trend":("S&P 500 "+str(sp["drawdown_pct"])+"% from 1y peak") if sp else "Unavailable","entry":"Model-specific scores; not a trade signal"}
    if not out["stocks"] and not out["indices"]: raise RuntimeError("No usable data; refusing to overwrite prior snapshot")
    if sp is None:
        raise RuntimeError("S&P 500 daily close unavailable")
    session = pd.Timestamp(sp["as_of"])
    eastern_now = datetime.now(ZoneInfo("America/New_York"))
    if not 0 <= (eastern_now.date() - session.date()).days <= 4:
        raise RuntimeError(f"S&P 500 close is stale: {session.date()}")
    if session.date() == eastern_now.date() and eastern_now.hour < 16:
        raise RuntimeError("Today's market session is still open")
    out["indices_final"] = True
    out["etfs"] = etf_rows(session)
    out["etf_data_version"] = ETF_DATA_VERSION
    out["etf_source"] = "Yahoo Finance adjusted and closing prices and cash events; published fund expenses"
    screen_candidates(out["stocks"], lambda ticker: yf.Ticker(ticker).get_news(count=12),
                      datetime.now(timezone.utc))
    screen_etfs(out["etfs"], lambda ticker: yf.Ticker(ticker).get_news(count=12), datetime.now(timezone.utc))
    screen_sec(out["stocks"], datetime.now(timezone.utc))
    out["performance"] = selection_performance()
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    Path("data").mkdir(exist_ok=True)
    temp=Path("data/latest.json.tmp");temp.write_text(json.dumps(out,indent=2,allow_nan=False));temp.replace("data/latest.json")
    print("Saved",len(out["stocks"]),"stocks and",len(out["indices"]),"indexes")
if __name__=="__main__":main()
