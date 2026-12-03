#!/usr/bin/env python3
"""Hong Kong Commercial Intelligence - fetch, verify, score and build the dashboard.

Usage:
    python3 run.py              # refresh everything and open the dashboard
    python3 run.py --no-open    # refresh without opening a browser
    python3 run.py --days 60    # property-news look-back window (default 90)
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import sys
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from intel import analyze, events, hkex, learn, property as prop, render, themes, transactions, translate, usersources  # noqa: E402
from intel.taxonomy import AREA_NAMES, SECTOR_NAMES  # noqa: E402

DATA = os.path.join(ROOT, "data")
HKT = dt.timezone(dt.timedelta(hours=8))


def collect(sources, label):
    results, health = [], []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fn): name for name, fn in sources}
        for f in cf.as_completed(futs):
            name = futs[f]
            try:
                items = f.result()
                results.extend(items)
                health.append({"group": label, "name": name, "ok": True, "count": len(items)})
                print(f"  ✓ {name}: {len(items)}")
            except Exception as e:  # keep going if one source is down
                health.append({"group": label, "name": name, "ok": False, "count": 0, "error": repr(e)[:200]})
                print(f"  ✗ {name}: {e!r}")
    return results, sorted(health, key=lambda h: h["name"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--public", action="store_true", help="also build the public site in docs/index.html")
    ap.add_argument("--no-snapshot", action="store_true", help="skip saving a dated snapshot")
    args = ap.parse_args()

    os.makedirs(os.path.join(DATA, "snapshots"), exist_ok=True)
    now = dt.datetime.now(HKT)
    today = now.date()
    t0 = time.time()

    print("Fetching industry events…")
    raw_ev, h1 = collect(events.SOURCES, "Events")
    print("Fetching property movements…")
    raw_pr, h2 = collect(prop.sources(args.days), "Property")
    print("Fetching building transactions…")
    raw_tx, h3 = collect(transactions.SOURCES, "Transactions")
    raw_fx, h4 = collect([("HKEXnews filings (named buyers / tenants)", hkex.filings)], "Transactions")
    h3 = h3 + h4
    print("Fetching topic news (AI infrastructure & property, logistics, luxury stores, security)…")
    raw_th, h5 = collect(themes.sources(60), "Topic news")
    h3 = h3 + h5

    # team sheet: learning data + sources added by users
    config = {}
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, ValueError):
        pass
    passcode = os.environ.get("SHEET_PASSCODE", "")
    sheet = None
    if passcode and config.get("sheets_url"):
        try:
            sheet = learn.fetch_state(config["sheets_url"], passcode)
        except Exception as e:
            print(f"Team sheet unavailable: {e}")
    user_srcs = [x for x in ((sheet or {}).get("sources") or []) if x.get("url", "").startswith("http")]
    user_news, user_events, user_health, user_urls = [], [], [], {}
    for src in user_srcs:
        try:
            n_items, n_events, err = usersources.scan(src)
        except Exception as e:
            n_items, n_events, err = [], [], repr(e)[:150]
        user_news += n_items
        user_events += n_events
        user_urls[src["id"]] = {x["url"] for x in n_items} | {x["url"] for x in n_events}
        user_health.append({"group": "User-added sources", "name": src["url"], "ok": not err, "count": len(n_items) + len(n_events),
                            "error": err, "sid": src["id"], "addedBy": src.get("addedBy", ""), "addedAt": src.get("addedAt", "")})
        print(f"  {'✓' if not err else '✗'} User source {src['url']}: {len(n_items)} headlines, {len(n_events)} events {err}")
    raw_ev = raw_ev + user_events
    raw_pr = raw_pr + user_news

    ev = analyze.build_events(raw_ev, today)
    pr = analyze.build_property(raw_pr, today, args.days)
    tx = analyze.build_transactions(raw_tx, raw_pr, today, filings=raw_fx)
    with open(os.path.join(DATA, "raw_themes.json"), "w", encoding="utf-8") as f:   # for offline tuning (not committed)
        json.dump([dict(x, date=x["date"].isoformat() if x.get("date") else None) for x in raw_th + raw_pr], f, ensure_ascii=False)
    th = {tid: themes.build(tid, raw_th + raw_pr, today) for tid in themes.THEMES}
    for recs in th.values():
        for r in recs:
            if r["company"]:
                r["links"] = analyze._links(r["company"])
    news = [r for recs in th.values() for r in recs]
    analyze.add_features(ev + pr + tx + news)
    for h in user_health:   # what each user-added source contributed
        urls = user_urls.get(h["sid"], set())
        tabs = {}
        for r in ev + pr + tx + news:
            if any(s.get("url") in urls for s in r.get("sources", [])):
                label = {"event": "Industry events", "property": "Office move-ins", "transaction": "Transactions"}.get(r["kind"]) or r.get("theme_label", r["kind"])
                tabs[label] = tabs.get(label, 0) + 1
        h["added"] = tabs
    translate.apply(ev, pr + news, tx)   # Chinese -> English, originals kept as *_zh

    # learn from the team's priority changes (needs the Sheet passcode, e.g. a GitHub secret)
    learning = {"overrides": 0, "features": [], "status": "not configured"}
    if sheet:
        try:
            rows = learn.fetch_overrides(config["sheets_url"], passcode, sheet)
            stats = learn.fit(rows)
            learn.apply(ev + pr + tx + news, stats)
            learning = dict(learn.summary(stats, len(rows)), status="ok")
            print(f"Learning: {len(rows)} priority changes, {len(stats)} features with enough examples")
        except Exception as e:  # never block the refresh on learning
            learning["status"] = f"unavailable ({e})"
            print(f"Learning skipped: {e}")

    # keep a deal's id stable when new articles join its group (PIC records key on it)
    map_path = os.path.join(DATA, "id_map.json")
    try:
        with open(map_path, encoding="utf-8") as f:
            id_map = json.load(f)
    except (OSError, ValueError):
        id_map = {}
    for rec in pr:
        prev = next((id_map[s["url"]] for s in rec["sources"] if s["url"] in id_map), None)
        if prev:
            rec["id"] = prev
        for s in rec["sources"]:
            id_map[s["url"]] = rec["id"]
    with open(map_path, "w", encoding="utf-8") as f:
        json.dump(id_map, f)

    # flag items not seen on previous runs
    hist_path = os.path.join(DATA, "history.json")
    try:
        with open(hist_path, encoding="utf-8") as f:
            history = json.load(f)
    except (OSError, ValueError):
        history = {}
    first_run = not history
    stamp = now.isoformat(timespec="seconds")
    for rec in ev + pr + tx + news:
        rec["first_seen"] = history.setdefault(rec["id"], stamp)
        rec["is_new"] = (not first_run) and rec["first_seen"] == stamp
    with open(hist_path, "w", encoding="utf-8") as f:
        json.dump(history, f)

    payload = {
        "generated": stamp, "property_days": args.days,
        "events": sorted(ev, key=lambda e: (e["start"], -e["score"])),
        "property": sorted(pr, key=lambda p: p["date"], reverse=True),
        "transactions": sorted(tx, key=lambda t: (t["group"], t["date"]), reverse=True),
        "themes": {tid: sorted(recs, key=lambda r: r["date"], reverse=True) for tid, recs in th.items()},
        "theme_labels": {tid: t["label"] for tid, t in themes.THEMES.items()},
        "user_sources": user_health,
        "learning": learning,
        "health": h1 + h2 + h3 + [{k: v for k, v in h.items() if k != "added"} for h in user_health], "sectors": SECTOR_NAMES, "areas": AREA_NAMES,
    }
    with open(os.path.join(DATA, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    if not args.no_snapshot:
        with open(os.path.join(DATA, "snapshots", now.strftime("%Y-%m-%d_%H%M") + ".json"), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

    out = render.write(payload, os.path.join(ROOT, "dashboard.html"))
    if args.public:
        out = render.write(payload, os.path.join(ROOT, "docs", "index.html"), "public.html", config)
    hi = sum(1 for r in ev + pr + tx + news if r["level"] == "HIGH")
    bad = [h["name"] for h in h1 + h2 + h3 if not h["ok"]]
    print(f"\nDone in {time.time() - t0:.0f}s: {len(ev)} events, {len(pr)} office move-ins, {len(tx)} transactions, " + ", ".join(f"{len(v)} {k}" for k, v in th.items()) + f", {hi} HIGH.")
    if bad:
        print("Sources unavailable this run: " + "; ".join(bad))
    print("Dashboard: " + out)
    if not args.no_open:
        webbrowser.open("file://" + out)


if __name__ == "__main__":
    main()
