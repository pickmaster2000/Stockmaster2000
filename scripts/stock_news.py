"""Check recent company headlines for material risks before qualifying a stock."""
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

RISK = re.compile(
    r"\b(?:cuts? (?:its )?(?:full.year |annual |revenue |earnings )?(?:guidance|outlook|forecast)"
    r"|lowers? (?:its )?(?:full.year |annual |revenue |earnings )?(?:guidance|outlook|forecast)"
    r"|(?:withdraws?|suspends?) (?:its )?(?:guidance|outlook|forecast)"
    r"|(?:cuts?|suspends?|eliminates?) (?:its )?(?:quarterly )?dividend"
    r"|(?:reports?|discloses?) (?:a )?material weakness"
    r"|(?:defaults? on|misses?) (?:its )?(?:debt|interest payment)"
    r"|files? for (?:chapter 11|bankruptcy)|receives? (?:a )?delisting notice"
    r"|(?:to |will )?restate(?:s)? (?:its )?(?:financial statements|earnings|results)"
    r"|(?:sec|doj) (?:opens?|launches?) (?:a |an )?(?:probe|investigation) into)\b",
    re.IGNORECASE,
)


POSITIVE = re.compile(r"\b(?:raises? (?:its )?(?:full.year |annual |earnings |revenue )?(?:guidance|outlook|forecast)|beats? (?:earnings|revenue) (?:estimates|expectations)|wins? (?:a )?major contract)\b", re.I)
CAUTION = re.compile(r"\b(?:misses? (?:earnings|revenue) (?:estimates|expectations)|announces? layoffs|faces? (?:a )?lawsuit|reports? (?:a )?data breach)\b", re.I)


def review_headlines(entries, ticker, name, now):
    # Strip common company suffixes from the issuer name used for title matching.
    company = re.split(r"[,()]|\s+(?:Inc\b|Corp\b|Corporation\b|Ltd\b|PLC\b|Holdings\b)", name, maxsplit=1, flags=re.I)[0].strip()
    words = [re.escape(company)] if len(company) >= 3 and company.upper() != ticker else []
    if len(ticker) >= 3:
        words.append(re.escape(ticker))
    identity = re.compile(r"(?<![\w])(?:" + "|".join(words) + r")(?![\w])", re.I) if words else None
    recent = {}
    for item in entries or []:
        content = item.get("content") or item
        title = content.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        try:
            published = (datetime.fromisoformat(content["pubDate"].replace("Z", "+00:00"))
                         if "pubDate" in content else datetime.fromtimestamp(content["providerPublishTime"], timezone.utc))
            if published.tzinfo is None or not now - timedelta(days=30) <= published <= now:
                continue
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        raw_link = (content.get("canonicalUrl") or {}).get("url") or content.get("link") or ""
        try:
            link = urlsplit(raw_link)
            url = raw_link if link.scheme == "https" and link.hostname else ""
        except ValueError:
            url = ""
        risk = RISK.search(title)
        # Require the issuer immediately after an investigation phrase or before
        # another event, with only a short gap for descriptors and punctuation.
        match = identity.search(title) if identity else None
        flagged = bool(risk and match and (
            (risk.group().lower().endswith(" into") and
             0 <= match.start() - risk.end() <= 5)
            or (not risk.group().lower().endswith(" into") and
                0 <= risk.start() - match.end() <= 13 and
                not re.search(r"\b(?:may|might|could|never|denies|rival)\b",
                              title[match.end():risk.start()], re.I))
        ))
        def tied(pattern):
            event = pattern.search(title)
            return bool(event and match and 0 <= event.start() - match.end() <= 13
                        and not re.search(r"\b(?:may|might|could|never|denies|rival)\b", title[match.end():event.start()], re.I))
        fresh = published >= now - timedelta(days=7)
        if not fresh and not flagged:
            continue
        sentiment = "high_risk" if flagged else "caution" if tied(CAUTION) else "positive" if tied(POSITIVE) else "neutral"
        headline = dict(title=title[:350], url=url, published_at=published.isoformat(), risk=flagged, sentiment=sentiment)
        recent.setdefault(title.casefold().strip(), headline)
    headlines = sorted(recent.values(), key=lambda h: ({"high_risk":3,"caution":2,"positive":1,"neutral":0}[h["sentiment"]], h["published_at"]), reverse=True)
    status = ("review" if headlines and headlines[0]["risk"] else
              "checked" if headlines else "no_recent_headlines")
    return dict(status=status, headlines=headlines[:4], sentiment=headlines[0]["sentiment"] if headlines else "unavailable")


def screen_candidates(stocks, fetch, now):
    candidates = [stock for stock in stocks if stock["opportunity"]["label"] == "Potential Buying Opportunity"]
    watchlist = sorted(
        (stock for stock in stocks if stock["opportunity"]["label"] == "Worth Watching"),
        key=lambda stock: (-stock["opportunity"]["score"], stock["ticker"]),
    )
    for stock in candidates + watchlist[:10]:
        ticker = stock["ticker"]
        opportunity = stock["opportunity"]
        try:
            review = review_headlines(fetch(ticker), ticker, stock["name"], now)
        except Exception as exc:
            print("News unavailable", ticker, type(exc).__name__)
            review = dict(status="unavailable", headlines=[], sentiment="unavailable")
        opportunity["news"] = review
        if review["status"] == "review":
            opportunity["label"] = "Needs News Review"
        print("News screen", ticker, review["status"], len(review["headlines"]))


# Sector proxies are screened once per refresh, not once per fund.
SECTOR_TERMS = {
    "XLK": "technology|software", "XLE": "oil|energy", "XLF": "banks|banking",
    "XLV": "healthcare|health care|pharma", "XLI": "industrials|manufacturing",
    "XLY": "consumer discretionary|retail", "XLP": "consumer staples",
    "XLU": "utilities", "XLB": "materials|mining", "XLRE": "real estate|REITs",
    "XLC": "communication services|media", "SMH": "semiconductors|chips",
    "SOXX": "semiconductors|chips", "QQQ": "technology|Nasdaq",
    "TLT": "Treasury yields|interest rates|Federal Reserve",
    "SPY": "S&P 500|stock market|equities",
}

def screen_etfs(rows, fetch, now):
    cache = {}
    for row in rows:
        ticker = row["ticker"]
        category = row["category"]
        proxy = ticker if ticker in SECTOR_TERMS else (
            "TLT" if category == "Fixed Income" else
            "QQQ" if category in ("Growth", "Emerging Technology") else "SPY")
        if proxy not in cache:
            try:
                entries = fetch(proxy)
                terms = re.compile(r"\b(?:" + SECTOR_TERMS[proxy] + r")\b", re.I)
                relevant = [e for e in entries or [] if terms.search(
                    str((e.get("content") or e).get("title", "")))]
                review = review_headlines(relevant, proxy, proxy, now)
                # Sector headlines are context, not evidence of fund-specific risk.
                review["status"] = "context" if review["headlines"] else "no_recent_headlines"
                review["sentiment"] = "neutral" if review["headlines"] else "unavailable"
                cache[proxy] = review
            except Exception:
                cache[proxy] = dict(status="unavailable", headlines=[], sentiment="unavailable")
        row["news"] = dict(cache[proxy], proxy=proxy)


def screen_sec(stocks, now):
    """Use public SEC submissions metadata; never infer filing contents."""
    import json
    import os
    import time
    from urllib.request import Request, urlopen
    candidates = [s for s in stocks if "news" in s["opportunity"]]
    agent = os.environ.get("SEC_USER_AGENT", "").strip()
    def get(url):
        time.sleep(0.15)
        with urlopen(Request(url, headers={"User-Agent": agent, "Accept-Encoding": "identity"}), timeout=8) as response:
            return json.load(response)
    mapping = {}
    if agent and candidates:
        try:
            mapping = {v["ticker"]: v["cik_str"] for v in get("https://www.sec.gov/files/company_tickers.json").values()}
        except Exception:
            pass
    for stock in candidates:
        result = dict(status="unavailable", filings=[])
        stock["opportunity"]["sec"] = result
        cik = mapping.get(stock["ticker"].replace(".", "-"))
        if not cik:
            continue
        try:
            recent = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
            for form, date, accession, items in zip(recent["form"], recent["filingDate"], recent["accessionNumber"], recent["items"]):
                age = (now.date() - datetime.fromisoformat(date).date()).days
                if not 0 <= age <= 30:
                    continue
                material = set(re.findall(r"\d\.\d\d", items or "")) & {"1.03", "2.04", "3.01", "4.02"}
                if form in ("8-K", "8-K/A") and material:
                    result["filings"].append(dict(date=date, form=form, items=sorted(material),
                        url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{accession}-index.htm"))
            result["status"] = "review" if result["filings"] else "checked"
            if result["filings"]:
                stock["opportunity"]["label"] = "Needs News Review"
        except Exception:
            result["status"] = "unavailable"
