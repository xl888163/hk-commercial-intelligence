"""Sources added by users on the dashboard (stored in the team Google Sheet).

For each URL the refresh:
  1. reads the page and any RSS / Atom feeds it advertises (or the site's usual feed paths),
     collecting headlines that link to the same website;
  2. reads schema.org Event data on the page (event listings);
  3. searches Google News (Hong Kong editions) restricted to that website for each dashboard topic.
Everything found is passed through the same relevance filters as the built-in
sources, so only items that fit a tab are added. Page text is treated as data.
"""
import datetime as dt
import email.utils
import html
import json
import re
import urllib.parse

from .net import fetch
from .property import google_news

SITE_QUERIES_EN = ["office relocate OR headquarters OR lease", "\"data centre\" OR \"data center\"", "land OR development OR tender",
                   "warehouse OR logistics", "flagship OR boutique OR store opens", "robbery OR burglary OR CCTV OR security",
                   "contract awarded", "exhibition OR conference OR summit OR forum"]
SITE_QUERIES_ZH = ["寫字樓 承租 OR 搬遷 OR 總部", "數據中心", "地皮 OR 重建 OR 招標", "物流 OR 倉庫", "旗艦店 OR 開幕 OR 新店",
                   "劫案 OR 爆竊 OR 閉路電視 OR 保安", "工程合約"]
CJK = re.compile(r"[一-鿿]")


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _date(s):
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).date()
    except Exception:
        pass
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _feed_items(xml, domain, sid):
    out = []
    for block in re.findall(r"<(?:item|entry)\b.*?</(?:item|entry)>", xml, re.S):
        title = _clean((re.search(r"<title[^>]*>(.*?)</title>", block, re.S) or [None, ""])[1].replace("<![CDATA[", "").replace("]]>", ""))
        link = re.search(r"<link[^>]*href=\"([^\"]+)\"", block) or re.search(r"<link>(.*?)</link>", block, re.S)
        date = re.search(r"<(?:pubDate|published|updated|dc:date)>(.*?)</", block, re.S)
        if title and link:
            out.append(_item(title, html.unescape(link.group(1).strip()), _date(date.group(1).strip()) if date else None, domain, sid))
    return out


def _item(title, url, date, domain, sid):
    return {"title": title, "url": url, "date": date or dt.date.today(), "publisher": domain, "publisher_url": "https://" + domain,
            "lang": "zh" if len(CJK.findall(title)) >= 2 else "en", "feed": f"User source: {domain}", "official": False,
            "summary": "", "user_source": sid}


def _events(page, url, sid):
    out = []
    for block in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        nodes = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for n in nodes:
            if not isinstance(n, dict) or "Event" not in str(n.get("@type", "")):
                continue
            s, e = _date(str(n.get("startDate", ""))[:10]), _date(str(n.get("endDate", n.get("startDate", "")))[:10])
            loc = n.get("location") or {}
            loc = loc[0] if isinstance(loc, list) and loc else loc
            venue = loc.get("name", "") if isinstance(loc, dict) else str(loc)
            if isinstance(loc, dict) and isinstance(loc.get("address"), dict):
                venue = ", ".join(x for x in (venue, loc["address"].get("addressLocality", "")) if x)
            if n.get("name") and s:
                out.append({"name": _clean(str(n["name"])), "start": s, "end": e or s, "venue": _clean(venue), "organiser": "",
                            "access": "Not stated in listing", "audience": "", "category": "Event (user-added source)",
                            "description": _clean(str(n.get("description", "")))[:300], "url": n.get("url") or url,
                            "source": f"User source: {urllib.parse.urlparse(url).netloc}", "source_url": url,
                            "official": False, "user_source": sid})
    return out


def scan(src, days=60):
    """Return (news_items, events, error) for one user-added source."""
    url, sid = src["url"], src["id"]
    domain = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    news, events, errors = [], [], []
    try:
        page = fetch(url)
        events += _events(page, url, sid)
        feeds = [html.unescape(h) for h in re.findall(r"<link[^>]+type=\"application/(?:rss|atom)\+xml\"[^>]+href=\"([^\"]+)\"", page, re.I)]
        feeds = [urllib.parse.urljoin(url, f) for f in feeds][:3] or [urllib.parse.urljoin(url, p) for p in ("/feed", "/rss")]
        for f in feeds:
            try:
                news += _feed_items(fetch(f), domain, sid)
            except Exception:
                pass
        # headlines linked from the page itself (same website, headline-length text)
        for href, text in re.findall(r"<a[^>]+href=\"([^\"#]+)\"[^>]*>(.*?)</a>", page, re.S | re.I):
            t = _clean(text)
            link = urllib.parse.urljoin(url, html.unescape(href))
            if domain in urllib.parse.urlparse(link).netloc and (len(t) >= 25 or len(CJK.findall(t)) >= 10):
                news.append(_item(t, link, None, domain, sid))
    except Exception as e:
        errors.append(f"page: {e}")
    for q in SITE_QUERIES_EN:
        try:
            news += [dict(x, user_source=sid) for x in google_news(f"site:{domain} {q}", "en", days)]
        except Exception as e:
            errors.append(str(e))
    for q in SITE_QUERIES_ZH:
        try:
            news += [dict(x, user_source=sid) for x in google_news(f"site:{domain} {q}", "zh", days)]
        except Exception as e:
            errors.append(str(e))
    seen, uniq = set(), []
    for n in news:
        if n["url"] not in seen:
            seen.add(n["url"])
            uniq.append(n)
    return uniq, events, ("; ".join(errors[:2]) if errors and not uniq and not events else "")
