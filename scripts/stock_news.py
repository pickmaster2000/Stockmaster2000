"""Check recent company headlines for material risks before qualifying a stock."""
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

RISK = re.compile(
    r"\b(?:cuts? (?:its )?(?:full.year |annual |revenue |earnings )?(?:guidance|outlook|forecast)"
    r"|lowers? (?:its )?(?:full.year |annual |revenue |earnings )?(?:guidance|outlook|forecast)"
    r"|(?:withdraws?|suspends?) (?:its )?(?:guidance|outlook|forecast)"
    r"|files? for (?:chapter 11|bankruptcy)|receives? (?:a )?delisting notice"
    r"|(?:to |will )?restate(?:s)? (?:its )?(?:financial statements|earnings|results)"
    r"|(?:sec|doj) (?:opens?|launches?) (?:a |an )?(?:probe|investigation) into)\b",
    re.IGNORECASE,
)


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
            if published.tzinfo is None or not now - timedelta(days=7) <= published <= now:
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
        headline = dict(title=title[:350], url=url, published_at=published.isoformat(), risk=flagged)
        recent.setdefault(title.casefold().strip(), headline)
    headlines = sorted(recent.values(), key=lambda h: (h["risk"], h["published_at"]), reverse=True)
    status = ("review" if headlines and headlines[0]["risk"] else
              "checked" if headlines else "no_recent_headlines")
    return dict(status=status, headlines=headlines[:4])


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
            review = dict(status="unavailable", headlines=[])
        opportunity["news"] = review
        if review["status"] == "review":
            opportunity["label"] = "Needs News Review"
        print("News screen", ticker, review["status"], len(review["headlines"]))
