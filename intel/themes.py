"""News-led lead tabs, following the team's commercial priority chart:

  infra     AI infrastructure & property  (1 data centre / AI builds, 2 major developments, 10 major infrastructure)
  logistics Logistics                     (3 new logistics / industrial developments)
  luxury    Luxury new stores             (4 luxury brands opening / relocating / refurbishing stores)
  security  Security industry news        (6 contract awards, 7 CCTV / AI, 8 incidents, 9 legislation / privacy)

Items are news headlines exactly as published, with links; every label, priority
and action plan here is rule-based sales guidance, not reported fact.
"""
import datetime as dt
import difflib
import hashlib
import re

from .analyze import _company, _keys  # noqa: F401  (shared extraction helpers)
from .companies import companies_in
from .property import google_news
from .taxonomy import AREA_UNSTATED, HK, NON_HK, area_for, building_for, sectors_for

HK_PUB = re.compile(r"scmp|south china morning|standard|hket|經濟|明報|hk01|香港01|on\.cc|東網|星島|信報|hkej|rthk|tvb|頭條|"
                    r"文匯|大公|dotdot|點新聞|now 新聞|有線|am730|晴報|news\.gov\.hk|info\.gov\.hk|hong kong free press|"
                    r"地產站|hong kong business|thevalue|etnet|經濟通|橙新聞|巴士的報|香港商報|the witness|集誌社|商台|881903", re.I)
HK_STRICT = re.compile(r"Hong Kong|香港|本港|九龍|新界|港島|Kowloon|New Territories|Lantau", re.I)
ABROAD = re.compile(r"\bU\.?S\.?\b|\bAmerican\b|美國|美股|Florida|Tampa|Melbourne|Sydney|Shanghai|上海|Beijing|Shenzhen|"
                    r"SoftBank|OpenAI|Nvidia|英偉達|法國|France|滬|- 國際", re.I)
OPENS_ELSEWHERE = re.compile(r"\bopens? (?:in|at) ([A-Z][a-z]+(?: [A-Z][a-z]+)?)")
NOISE = re.compile(r"stocks? |hang seng index|\bHSI\b|bull-bear|visual insights|estimates|forecast|survey|\bloan\b(?! .*data cent)|"
                   r"urges|policy address|施政報告|立法會|議員|恒指|港股|牛熊|指數|快訊|roundup|this week in|寰海明察|"
                   r"工人|受傷|意外|死亡|injur|accident|季息|薪酬|人才|人物誌|火災|棚架|\bfire\b|^(?:opinion|editorial)|社評|評論|\bshares? (?:rise|fall|jump|slump)|股價|\bstocks?\b|earnings|業績|"
                   r"^(?:how|why|what|could|can|is|are|will)\b|\?\s*$|搬屋吉日|horoscope|星座", re.I)


def _id(*p):
    return hashlib.sha1("|".join(map(str, p)).encode()).hexdigest()[:12]


def _rx(s):
    return re.compile(s, re.I)


BRANDS = (r"louis vuitton|\blv\b|(?<!federated )chanel|herm[eè]s|\bdior\b|gucci|prada|cartier|tiffany|bulgari|bvlgari|van cleef|rolex|patek|"
          r"\bomega\b|burberry|fendi|celine|loewe|balenciaga|saint laurent|\bysl\b|bottega|valentino|givenchy|moncler|graff|"
          r"chopard|piaget|audemars|richard mille|harry winston|de beers|montblanc|zegna|brunello|loro piana|miu miu|"
          r"chow tai fook|chow sang sang|luk fook|emperor watch|vacheron|jaeger|iwc|breitling|tag heuer|hublot|longines|"
          r"周大福|周生生|六福|英皇鐘錶|愛馬仕|香奈兒|路易威登|迪奧|古馳|普拉達|卡地亞|蒂芙尼|寶格麗|勞力士|百達翡麗|梵克雅寶|"
          r"巴寶莉|芬迪|思琳|羅意威|巴黎世家|聖羅蘭|葆蝶家|華倫天奴|紀梵希|盟可睞|蕭邦|伯爵|愛彼|萬寶龍|傑尼亞")

THEMES = {
    "infra": {
        "label": "AI infrastructure & property",
        "queries_en": ['"Hong Kong" "data centre" OR "data center"', '"Hong Kong" AI computing centre OR supercomputing',
                       '"Hong Kong" land sale site awarded OR tender', '"Hong Kong" commercial development project site',
                       '"Hong Kong" new building completion OR "topping out" tower', '"Hong Kong" "Northern Metropolis" development OR project',
                       '"Hong Kong" airport OR MTR OR stadium OR "Kai Tak" project contract'],
        "queries_zh": ["數據中心 香港", "人工智能 算力中心 香港", "地皮 中標 香港", "賣地 商業 香港",
                       "北部都會區 項目 發展", "新田科技城", "重建 商業項目 香港", "機管局 OR 港鐵 工程 項目"],
        "subcats": [
            ("Data centre / AI infrastructure", _rx(r"data[- ]?cent(?:er|re)|colocation|hyperscal|AI (?:computing|supercomput|cloud)|"
                                                   r"computing (?:centre|center|hub)|cloud region|server farm|數據中心|資料中心|算力|超算|智算"), 5),
            ("Major development / new building", _rx(r"land sale|land tender|\bsites? (?:sold|awarded|tender)|tender (?:award|result)|wins? .{0,30}site|"
                                                    r"redevelopment|topping[- ]out|groundbreaking|(?:construction|works) (?:start|begin|commence)|"
                                                    r"complet(?:ed|ion) of .{0,40}(?:tower|building|project)|地皮|賣地|中標|批出|重建|落成|平頂|動工|奪地|投地"), 3),
            ("Major infrastructure", _rx(r"(?:northern metropolis|airport|three-runway|\bMTR\b|railway|rail link|stadium|sports park|"
                                         r"\bport\b|bridge|tunnel|san tin|hung shui kiu|lok ma chau|kai tak|北部都會區|新田|洪水橋|"
                                         r"機場|三跑|港鐵|鐵路|體育園|大橋|隧道|啟德).{0,80}(?:contract|tender|award|construction|works|"
                                         r"commenc|groundbreak|complet|open(?:s|ing)|launch|expression of interest|招標|批出|合約|動工|施工|竣工|落成|啟用|開通|意向書)|"
                                         r"(?:contract|tender|award|construction|works|招標|批出|合約|動工|施工).{0,80}(?:northern metropolis|airport|"
                                         r"three-runway|\bMTR\b|railway|stadium|san tin|hung shui kiu|北部都會區|新田|洪水橋|機場|港鐵|鐵路)"), 3),
        ],
        "exclude": _rx(r"\bflats?\b|home ?buyers?|mortgage|樓盤|新盤|按揭|示範單位|呎價.{0,6}住宅|二手|租金指數|"
                       r"singapore|malaysia|johor|japan|korea|australia|shanghai|beijing|shenzhen|guangzhou|mainland cloud|outage(?! .*hong kong)"),
        "sector": "Infrastructure & Construction",
        "who": "Developer project director, main contractor, M&E / ELV consultant, data-centre operator security & facilities heads",
        "plans": {
            "Data centre / AI infrastructure": [
                "Identify the operator / developer, main contractor and M&E consultant from the article or the developer's announcement.",
                "Ask for the security design and procurement timeline (perimeter, access control and mantraps, CCTV and analytics, control room).",
                "Offer integrated data-centre security: specialist guarding, screening, SOC remote viewing and MySecuritas audit reporting.",
                "Update Status after each contact."],
            "Major development / new building": [
                "Identify the developer, main contractor and security / ELV consultant before the security package is tendered.",
                "Offer construction-site guarding, mobile patrol and temporary CCTV with remote viewing now.",
                "Track completion: future occupiers and the property manager are the next route in for building security.",
                "Update Status after each contact."],
            "Major infrastructure": [
                "Identify the government / MTR / Airport Authority project owner, main contractors and consultants.",
                "Watch the tender schedule for security and ELV packages; register interest with the main contractors.",
                "Offer construction-phase guarding, patrol and temporary CCTV; position for the operational security contract.",
                "Update Status after each contact."],
        },
        "high": 6, "med": 4,
    },
    "logistics": {
        "label": "Logistics",
        "queries_en": ['"Hong Kong" warehouse OR "logistics centre" OR "logistics hub" new OR opens OR acquires OR lease',
                       '"Hong Kong" cold storage OR "cold chain" facility', '"Hong Kong" airport cargo OR "e-commerce" logistics centre',
                       '"Hong Kong" industrial building development OR redevelopment'],
        "queries_zh": ["物流中心 香港 新", "倉庫 OR 貨倉 香港 租用 OR 購入 OR 落成", "冷庫 OR 冷鏈 香港", "物流園 OR 物流樞紐 香港", "工廈 重建 OR 發展 香港"],
        "subcats": [
            ("Logistics / industrial development", _rx(r"warehouses?\b(?!-)|logistics (?:centre|center|hub|park|facility|campus|building)|"
                                                       r"cold (?:storage|store)|fulfil+ment (?:centre|center)|distribution (?:centre|center)|"
                                                       r"cargo (?:terminal|centre|center|facility)|industrial building|godown|"
                                                       r"物流中心|物流園|物流樞紐|倉庫|貨倉|冷庫|工廈|配送中心|貨運站|貨運中心"), 4),
        ],
        "require": _rx(r"new|opens?|opening|launch|acquir|buys?|lease|leasing|develop|construct|complet|expan|tender|site|"
                       r"落成|開幕|啟用|購入|買入|租用|承租|發展|興建|擴充|招標|中標|重建|新"),
        "exclude": _rx(r"\bshares?\b|股價|業績|earnings|finance deal|financing|payment|debt|suicide|charcoal|自殺|燒炭|"
                       r"(?<!全)單位|明星|藝人|入市|住宅|伙|\bflats?\b|低層戶|高層戶|呎價|"
                       r"singapore|shenzhen|mainland(?!.*hong kong)"),
        "sector": "Logistics & Supply Chain",
        "who": "Operations director and security / loss-prevention manager of the logistics operator; developer / landlord asset manager",
        "plans": {
            "Logistics / industrial development": [
                "Identify the operator or developer and when the facility opens or changes hands.",
                "Contact operations / security management: yard and dock access control, perimeter CCTV and intruder alarms with SOC response.",
                "Offer guarding and mobile patrol bundled with technology (integrated guarding + tech), plus cargo / supply-chain risk intelligence.",
                "Update Status after each contact."],
        },
        "high": 6, "med": 4,
    },
    "luxury": {
        "label": "Luxury new stores",
        "queries_en": ['"Hong Kong" luxury flagship store opens OR reopens', '"Hong Kong" boutique opens "Canton Road" OR Central OR "Causeway Bay" OR "Tsim Sha Tsui"',
                       'luxury brand "Hong Kong" store relocate OR renovation OR refurbished', '"Hong Kong" jewellery OR watch store opens'],
        "queries_zh": ["名牌 旗艦店 開幕 香港", "奢侈品 店舖 進駐 廣東道 OR 中環 OR 銅鑼灣", "旗艦店 翻新 OR 重開 香港", "珠寶 OR 鐘錶 新店 開幕 香港",
                       "名店 租用 廣東道 OR 羅素街 OR 皇后大道中"],
        "subcats": [
            ("Luxury store opening / relocation / refurbishment", _rx(BRANDS + r"|luxury|flagship|boutique|jewel+ery|watch|名牌|奢侈|名店|旗艦|珠寶|鐘錶|名錶"), 4),
        ],
        "require": _rx(r"open|launch|relocat|renovat|refurbish|reopen|new (?:store|boutique|flagship)|lease|move|expan|"
                       r"開幕|開業|進駐|遷|翻新|重開|開設|新店|租用|承租|擴充|首間|全新"),
        "exclude": _rx(r"\bclos(?:e|es|ing|ure)\b|結業|撤出|執笠|退租|\bshares?\b|股價|業績|online only|singapore|macau|澳門|深圳|上海|"
                       r"federated hermes|supermarket|超市|asset manag|philippines|clark\b|manila|office\b(?! .*(?:store|boutique))|"
                       r"hotel|resort|酒店|快訊|roundup|this week|shanghai|劇場|theatre|總部|headquarter|寫字樓|限量|limited edition|系列|collection"),
        "store": _rx(r"store|boutique|flagship|\bshop|outlet|maison|店|舖|旗艦|專門店"),
        "brand": _rx(BRANDS),
        "sector": "Luxury & HNW Goods",
        "who": "Brand retail / store operations director, regional loss-prevention head, the mall's security & operations manager",
        "plans": {
            "Luxury store opening / relocation / refurbishment": [
                "Identify the brand's retail operations / loss-prevention lead and the landlord's mall security manager.",
                "Get the fit-out and opening timeline: security design is fixed early in a store fit-out.",
                "Pitch luxury retail protection: CCTV with analytics, access control, high-grade intruder alarms with SOC response, trained guarding and VIP / launch-event security.",
                "Update Status after each contact."],
        },
        "high": 6, "med": 4,
    },
    "security": {
        "label": "Security industry news",
        "queries_en": ['"Hong Kong" construction contract awarded main contractor', '"Hong Kong" CCTV OR "facial recognition" OR surveillance AI',
                       '"Hong Kong" robbery OR burglary OR theft jewellery OR shop OR warehouse', '"Hong Kong" security guard licence OR "security industry"',
                       '"Hong Kong" privacy commissioner CCTV OR data', '"Hong Kong" "critical infrastructure" law OR ordinance'],
        "queries_zh": ["工程合約 批出 香港", "閉路電視 OR 人臉識別 OR 天眼 香港", "劫案 OR 爆竊 OR 盜竊 金舖 OR 珠寶 OR 貨倉", "保安員 OR 保安業 香港 新規 OR 許可證",
                       "私隱專員 閉路電視 OR 資料", "關鍵基礎設施 條例"],
        "subcats": [
            ("Construction contract award", _rx(r"contract (?:award|win|won)|awarded .{0,40}contract|wins? .{0,30}contract|secures? .{0,30}contract|"
                                                r"批出.{0,15}(?:合約|工程)|獲批.{0,10}合約|奪.{0,6}合約|中標.{0,10}工程|工程.{0,6}中標"), 3),
            ("CCTV / AI / facial recognition", _rx(r"\bcctv\b|surveillance|facial recognition|video analytics|camera|smart lamppost|"
                                                   r"閉路電視|人臉識別|面部識別|天眼|監控鏡頭|智慧燈柱"), 2),
            ("Security incident", _rx(r"robbery|robbed|burglar|break-in|theft|stolen|intrud|heist|ram-raid|cargo theft|outage|"
                                      r"劫案|打劫|搶劫|爆竊|盜竊|偷竊|失竊|入屋|闖入|遇襲|行劫"), 2),
            ("Legislation / licensing / privacy", _rx(r"(?=.*(?:security (?:guard|industry|company|personnel)|guarding|\bcctv\b|surveillance|"
                                                      r"facial recognition|privacy|personal data|pcpd|sgsia|critical infrastructure|"
                                                      r"保安|護衛|閉路電視|人臉識別|私隱|個人資料|關鍵基礎設施))"
                                                      r"(?=.*(?:legislat|ordinance|\blaw\b|licen[cs]|regulat|guideline|code of practice|amend|"
                                                      r"條例|立法|法例|許可證|規管|指引|修訂|守則))"), 3),
        ],
        "require": None,
        "exclude": _rx(r"national security|國安|nsl|article 23|二十三條|cyber ?attack(?! .*cctv)|\bshares?\b|股價|"
                       r"\bSFC\b|證監會|type \d+ licen|virtual asset|stablecoin|crypto|虛擬資產|穩定幣|san tin technopole|"
                       r"singapore|mainland|taiwan|台灣|澳門|macau|\bus\b|u\.s\.|\buk\b|europe"),
        "commercial_target": _rx(r"\bshop|\bstore|jewel+ery (?:shop|store)|watch (?:shop|store)|\bbank\b|money changer|office|mall|warehouse|"
                                 r"cargo|construction site|data cent|factory|restaurant|hotel|金舖|珠寶店|珠寶行|錶行|名店|商舖|店舖|商場|銀行|"
                                 r"找換店|寫字樓|貨倉|貨物|工地|地盤|工廠|酒店|數據中心|周生生|周大福|六福|謝瑞麟"),
        "residential": _rx(r"\bflat\b|\bhome\b|house|residence|villa|家中|住宅|獨立屋|村屋|單位|屋苑|花園|邨"),
        "high_value": _rx(r"jewel|watch|gold|bank|data cent|cargo|warehouse|luxury|金舖|珠寶|鐘錶|錶行|銀行|數據中心|貨倉|名店"),
        "sector": "Security & Safety",
        "who": "Account managers, security consultants and the clients most exposed to the topic",
        "plans": {
            "Construction contract award": [
                "Note the developer / client, the main contractor and the MEP contractor named in the award.",
                "Contact the main contractor's procurement / MEP team about the security and ELV sub-package and site guarding.",
                "Find the project's security consultant and get Securitas on the tender list.",
                "Update Status after each contact."],
            "CCTV / AI / facial recognition": [
                "Read the article and note the technology, the user organisation and any privacy conditions.",
                "Use it as a talking point with ES clients: analytics, privacy-by-design, integration and operational use.",
                "Flag to the ES product team if a vendor or partnership opportunity appears.",
                "Update Status once shared."],
            "Security incident": [
                "Identify the type of site and sector affected (e.g. jewellery shop, warehouse, data centre, office).",
                "Approach similar businesses nearby or in the same sector with a risk assessment and Risk Intelligence alerting.",
                "Offer quick-win upgrades: intruder alarm with SOC response, CCTV with remote viewing, guarding or mobile patrol.",
                "Update Status after each contact."],
            "Legislation / licensing / privacy": [
                "Summarise what changes (guarding manpower, licensing, CCTV, facial recognition, footage storage) and when.",
                "Brief account managers and operations on the impact on Securitas services and client requirements.",
                "Send affected clients a short advisory and offer a compliance review.",
                "Update Status once shared."],
        },
        "high": 6, "med": 3,
    },
}


def sources(days=60):
    out = []
    for tid, t in THEMES.items():
        for q in t["queries_en"]:
            out.append((f"{t['label']} search (EN): {q[:60]}", (lambda q=q: google_news(q, "en", days))))
        for q in t["queries_zh"]:
            out.append((f"{t['label']} search (中文): {q}", (lambda q=q: google_news(q, "zh", days))))
    return out


def _value(text):
    m = re.search(r"(HK\$|US\$|\$)\s?([\d\.,]+)\s*(billion|bn|b|million|mn|m)\b", text, re.I)
    if m:
        v = float(m.group(2).replace(",", "")) * (1e9 if m.group(3).lower() in ("billion", "bn", "b") else 1e6)
        return v * (7.8 if m.group(1).upper() == "US$" else 1), m.group(0)
    m = re.search(r"([\d\.]+)\s*億", text)
    return (float(m.group(1)) * 1e8, m.group(0)) if m else (None, "")


def _size(text):
    m = re.search(r"([\d,\.]+)\s*(萬)?\s*(?:sq\.?\s?ft|square[- ]f(?:ee|oo)t|平方呎|方呎|呎)", text, re.I)
    if not m:
        return None, ""
    return int(float(m.group(1).replace(",", "")) * (10_000 if m.group(2) else 1)), m.group(0)


def build(theme_id, raw_items, today, days=60):
    t = THEMES[theme_id]
    cutoff = today - dt.timedelta(days=days)
    seen, items = set(), []
    for r in raw_items:
        if not r.get("date") or r["date"] < cutoff or r["date"] > today + dt.timedelta(days=1):
            continue
        title = re.sub(r"\s*\(\d{1,2}:\d{2}\).*$|\s+-\s+\d{8}\s+-.*$|\|香港經濟日報$", "", r["title"]).strip()
        norm = re.sub(r"\W", "", title.lower())
        if r["url"] in seen or norm in seen or len(title) < 12:
            continue
        seen.update({r["url"], norm})
        if NOISE.search(title) or t["exclude"].search(title):
            continue
        if NON_HK.search(title) and not HK.search(title) and not area_for(title):
            continue
        if not (HK_STRICT.search(title) or area_for(title) or HK_PUB.search(f"{r['publisher']} {r.get('publisher_url', '')}") or r.get("official")):
            continue
        if NON_HK.search(title) and not HK_STRICT.search(title) and not area_for(title):
            continue
        if r["lang"] == "en" and not (HK_STRICT.search(title) or area_for(title) or r.get("official")):
            continue   # English headlines must say they are about Hong Kong
        if ABROAD.search(title) and not re.search(r"(?:in|to|at) (?:Hong Kong|HK)|在港|香港(?:設|開|建|擴)", title):
            continue
        m_else = OPENS_ELSEWHERE.search(title)
        if m_else and not (HK_STRICT.search(m_else.group(1)) or area_for(m_else.group(1))):
            continue
        if t.get("require") is not None and not t["require"].search(title):
            continue
        hits = [(name, pts) for name, rx, pts in t["subcats"] if rx.search(title)]
        if not hits:
            continue
        if theme_id == "luxury" and not ((t["brand"].search(title) or re.search(r"luxury|奢侈|名牌|名店", title, re.I)) and t["store"].search(title)):
            continue
        sub, base = max(hits, key=lambda h: h[1])
        if theme_id == "security" and sub == "Security incident" and (not t["commercial_target"].search(title) or t["residential"].search(title)):
            continue   # thefts from homes etc.: not a lead for commercial security
        known = [c for c, _, landlord in companies_in(title) if not landlord]
        company = known[0] if known else _company(title, r["lang"], [])
        if company and (company[-1] in ".,:;!?" or company[0].islower() or len(company) > 40 or
                        re.search(r"品牌|奢侈|集團$|公司$|^(?:On|The|A)$", company)):
            company = ""
        building, b_area = building_for(title)
        value, value_txt = _value(title)
        size, size_txt = _size(title)
        ents = {c for c, _, _ in companies_in(title)} | ({company} if company else set())
        items.append({"ents": ents, "title": title, "url": r["url"], "date": r["date"], "publisher": r["publisher"] or r.get("feed", ""),
                      "lang": r["lang"], "sub": sub, "base": base, "company": company, "building": building or "",
                      "area": b_area or area_for(title) or AREA_UNSTATED, "value": value, "value_txt": value_txt,
                      "size": size, "size_txt": size_txt, "user_source": r.get("user_source", "")})

    # group reports of the same story
    groups = []
    for it in sorted(items, key=lambda x: x["date"]):
        for g in groups:
            h = g[0]
            if abs((h["date"] - it["date"]).days) > 14 or h["sub"] != it["sub"]:
                continue
            same_co = it["company"] and it["company"].lower() == h["company"].lower()
            same_ent = bool(it["ents"] & h["ents"]) and (it["area"] == h["area"] or AREA_UNSTATED in (it["area"], h["area"]))
            same_value = it["value"] and h["value"] and abs(it["value"] - h["value"]) <= 0.05 * max(it["value"], h["value"])
            same_place = it["area"] == h["area"] != AREA_UNSTATED and (it["size"] and it["size"] == h["size"])
            similar = difflib.SequenceMatcher(None, h["title"].lower(), it["title"].lower()).ratio() > 0.55
            if same_co or same_ent or same_value or same_place or similar:
                g.append(it)
                break
        else:
            groups.append([it])

    out = []
    for g in groups:
        g.sort(key=lambda x: (x["lang"] != "en", -bool(x["company"]), x["date"]))
        p = g[0]
        pubs = sorted({x["publisher"] for x in g})
        company = p["company"] or next((x["company"] for x in g if x["company"]), "")
        value = max((x["value"] for x in g if x["value"]), default=None)
        size = max((x["size"] for x in g if x["size"]), default=None)
        score, reasons = p["base"], [f"{t['label']}: {p['sub']} (+{p['base']})"]

        def add(n, why):
            nonlocal score
            score += n
            reasons.append(f"{why} (+{n})")

        joined = " ".join(x["title"] for x in g)
        if company: add(2, f"Named organisation: {company}")
        if value and value >= 1e9: add(2, f"Large value ({next(x['value_txt'] for x in g if x['value'] == value)})")
        elif value and value >= 2e8: add(1, f"Value {next(x['value_txt'] for x in g if x['value'] == value)}")
        if size and size >= 100_000: add(2, f"Large space ({size:,} sq ft)")
        elif size and size >= 20_000: add(1, f"{size:,} sq ft")
        if theme_id == "luxury" and t["brand"].search(joined): add(1, "Recognised luxury brand")
        if theme_id == "luxury" and p["area"] in ("Central / Sheung Wan", "Admiralty", "Tsim Sha Tsui / West Kowloon", "Causeway Bay"):
            add(1, f"Prime retail district: {p['area']}")
        if theme_id == "security" and p["sub"] == "Security incident" and t["high_value"].search(joined):
            add(2, "High-value target (jewellery, bank, warehouse, data centre…)")
        if len(pubs) >= 2: add(1, f"Reported by {len(pubs)} outlets")
        level = "HIGH" if score >= t["high"] else "MEDIUM" if score >= t["med"] else "LOW"
        if level == "LOW":
            continue   # keep these tabs to items worth acting on
        secs = [t["sector"]] + [s for s in sectors_for(joined) if s not in ("Other", t["sector"])][:2]
        out.append({
            "id": _id(theme_id, re.sub(r"\W", "", p["title"].lower())[:80], p["date"]), "kind": theme_id,
            "theme_label": t["label"], "category": p["sub"],
            "headline": p["title"], "date": max(x["date"] for x in g).isoformat(), "first_reported": min(x["date"] for x in g).isoformat(),
            "month": max(x["date"] for x in g).strftime("%Y-%m"), "company": company, "building": p["building"] or next((x["building"] for x in g if x["building"]), ""),
            "area": p["area"] if p["area"] != AREA_UNSTATED else next((x["area"] for x in g if x["area"] != AREA_UNSTATED), AREA_UNSTATED),
            "size_txt": next((x["size_txt"] for x in g if x["size"] == size), "") if size else "",
            "value_txt": next((x["value_txt"] for x in g if x["value"] == value), "") if value else "",
            "sectors": secs, "sector": secs[0], "who": t["who"], "pitch": "", "actions": list(t["plans"][p["sub"]]),
            "links": [], "sources": [{"name": x["publisher"], "url": x["url"], "title": x["title"], "date": x["date"].isoformat(),
                                      "user_source": x["user_source"]} for x in sorted(g, key=lambda x: x["date"])],
            "verification": f"Corroborated by {len(pubs)} outlets" if len(pubs) >= 2 else "Single outlet: open source to confirm",
            "score": score, "level": level, "thresholds": [t["high"], t["med"]], "reasons": reasons,
        })
    return out
