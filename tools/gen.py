#!/usr/bin/env python3
"""Build data.json for the dashboard from dated public sources.

Section-driven: every section is one entry in SECTIONS with its own fetch/parse
function, and the page renders whatever sections the data carries (see
docs/adding-a-section.md). Each section records the date its own numbers belong
to (asOf), never the time the job ran, so the page can label stale data instead
of relabelling it as today.

Sources
  matches : filgoal.com/matches?date=YYYY-MM-DD  (JSON-LD SportsEvent list)
            + the day's filgoal article for broadcasters, only where stated
  weather : api.open-meteo.com for Shebin El Kom (current + today's high/low)
  cpa/mn  : news.google.com RSS search
  gold    : eg-pricey.com/prices/gold-21|24|18 (iSagha + Egyptian banks)
  goods   : eg-pricey.com/food (national averages from IDSC government data)
"""
import json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

CAIRO = timezone(timedelta(hours=2))
UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) Chrome/131 Mobile", "Accept-Language": "ar,en;q=0.8"}
AR_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "مايو": 5, "يونيو": 6,
             "يوليو": 7, "أغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12}
LAT, LON = 30.5553, 31.0106  # شبين الكوم


def fetch(url, timeout=35):
    parts = urllib.parse.urlsplit(url)
    safe = "/%:?=&+.,~-"
    u = urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                 urllib.parse.quote(parts.path, safe=safe),
                                 urllib.parse.quote(parts.query, safe=safe), ""))
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "cp1256"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def flat(html):
    t = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    t = re.sub(r"<[^>]+>", "|", t)
    return re.sub(r"\|+", "|", t)


def ar_date(text, default_year=None):
    m = re.search(r"(\d{1,2})\s+(%s)(?:\s+(\d{4}))?" % "|".join(AR_MONTHS), text)
    if not m:
        return None
    year = int(m.group(3)) if m.group(3) else (default_year or datetime.now(CAIRO).year)
    return "%04d-%02d-%02d" % (year, AR_MONTHS[m.group(2)], int(m.group(1)))


# ---------------- matches ----------------
PREFERRED = ("الدوري المصري", "الدوري السعودي", "كأس ملك إسبانيا", "كأس الرابطة الإنجليزية",
             "الدوري الإنجليزي", "الدوري الإسباني", "الدوري الإيطالي", "الدوري الألماني",
             "الدوري الفرنسي", "الدوري البرتغالي", "دوري أبطال أوروبا", "كأس إيطاليا",
             "الدوري الأوروبي", "كأس مصر")


def filgoal_matches(day):
    html = fetch("https://www.filgoal.com/matches?date=" + day)
    events = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("@type") == "SportsEvent":
                    events.append(node)
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    out, seen = [], set()
    for e in events:
        home = ((e.get("homeTeam") or {}).get("name") or "").strip()
        away = ((e.get("awayTeam") or {}).get("name") or "").strip()
        desc = e.get("description") or ""
        if not home or not away or "|" in home or "|" in away:
            continue
        if any(k in desc for k in ("كرة الطائرة", "كرة يد", "كرة اليد", "كرة السلة", "سلة")):
            continue
        start = e.get("startDate") or ""
        if not start.startswith(day):
            continue
        comp = ""
        m = re.search(r"في بطولة (.+?)(?:\s+-\s+|$)", desc)
        if m:
            comp = re.sub(r"\s+", " ", m.group(1)).strip()
        key = (home, away, start)
        if key in seen:
            continue
        seen.add(key)
        out.append({"t": start[11:16], "home": home, "away": away, "comp": comp})
    out.sort(key=lambda x: x["t"])
    return [m for m in out if any(p in m["comp"] for p in PREFERRED)] or out


def filgoal_channels():
    """Broadcasters, only where the day's article states them explicitly."""
    try:
        home = fetch("https://www.filgoal.com/")
        links = re.findall(r'href="(/articles/\d+/[^"]+)"[^>]*>([^<]{0,160})', home)
        cands = [h for h, t in links if "مواعيد مباريات اليوم" in t]
        if not cands:
            return {}
        art = fetch("https://www.filgoal.com" + cands[0])
        txt = re.sub(r"<[^>]+>", "\n", art)
        pat = re.compile(r"^(.+?)\s*×\s*(.+?)\s*\.*\s*الساعة\s*([\d:]+)\s*(?:مساءً|صباحاً|مساء|صباح)?\s*\.?\s*عبر\s*(?:قناة\s*|منصة\s*)?(.+)$")
        out = {}
        for line in (l.strip() for l in txt.split("\n")):
            m = pat.match(line)
            if not m:
                continue
            ch = re.sub(r"\s*(HD|hd)\s*$", "", m.group(4)).strip(" .")
            if ch:
                out[(m.group(1).strip(), m.group(2).strip())] = ch
        return out
    except Exception:
        return {}


def build_matches():
    day = datetime.now(CAIRO).strftime("%Y-%m-%d")
    items = filgoal_matches(day)[:10]
    chans = filgoal_channels()
    for m in items:
        ch = chans.get((m["home"], m["away"]))
        if ch:
            m["ch"] = ch
    return {"asOf": day, "source": "FilGoal", "items": items}


# ---------------- weather ----------------
WMO = {0: "صافي", 1: "صافي تقريبًا", 2: "غيوم متفرقة", 3: "غايم", 45: "شبورة", 48: "شبورة متجمدة",
       51: "رذاذ خفيف", 53: "رذاذ", 55: "رذاذ غزير", 61: "مطر خفيف", 63: "مطر", 65: "مطر غزير",
       71: "تلج خفيف", 73: "تلج", 75: "تلج غزير", 80: "زخات مطر", 81: "زخات قوية", 82: "زخات عنيفة",
       95: "رعد", 96: "رعد وحبات تلج", 99: "رعد قوي وحبات تلج"}


def build_weather():
    """Shebin El Kom: current condition, today's and tomorrow's high/low."""
    geo = json.loads(fetch("https://geocoding-api.open-meteo.com/v1/search?name="
                           + urllib.parse.quote("شبين الكوم") + "&count=1&language=ar&format=json"))
    res = (geo.get("results") or [None])[0]
    if not res:
        raise RuntimeError("could not resolve Shebin El Kom")
    lat, lon, place = res["latitude"], res["longitude"], res["name"]
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code"
           "&daily=temperature_2m_max,temperature_2m_min,weather_code"
           "&timezone=Africa%%2FCairo&forecast_days=2" % (lat, lon))
    j = json.loads(fetch(url, 25))
    cur, day = j["current"], j["daily"]
    items = [
        {"label": "دلوقتي", "value": "%d° · %s" % (round(cur["temperature_2m"]), WMO.get(int(cur["weather_code"]), "—"))},
        {"label": "النهاردة (عظمى / صغرى)", "value": "%d° / %d°" % (round(day["temperature_2m_max"][0]), round(day["temperature_2m_min"][0]))},
        {"label": "بكرة (عظمى / صغرى)", "value": "%d° / %d° · %s" % (round(day["temperature_2m_max"][1]), round(day["temperature_2m_min"][1]), WMO.get(int(day["weather_code"][1]), "—"))},
    ]
    return {"asOf": cur["time"][:10], "updated": cur["time"][11:16],
            "source": "Open-Meteo · " + place, "place": place, "items": items}


# ---------------- news feeds ----------------
def news_dt(pub):
    """pubDate (RFC 822, usually GMT) -> datetime in Cairo, or None."""
    from email.utils import parsedate_to_datetime
    try:
        d = parsedate_to_datetime(pub or "")
        if d is None:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(CAIRO)
    except Exception:
        return None


def news_strip(items):
    """drop the internal datetime key before writing json"""
    return [{k: v for k, v in it.items() if k != "_dt"} for it in items]


def news_meta(items, source):
    """asOf = the newest item's own date; updated = when we fetched."""
    dts = [it["_dt"] for it in items if it.get("_dt")]
    newest = max(dts) if dts else None
    return {"asOf": newest.strftime("%Y-%m-%d") if newest else None,
            "updated": datetime.now(CAIRO).strftime("%H:%M"),
            "source": source,
            "items": news_strip(items)}


def feed_xml(url, tries=3):
    """Google News answers 429 when several feeds are pulled back to back; back off and retry."""
    last = None
    for i in range(tries):
        try:
            return fetch(url)
        except Exception as e:
            last = e
            if "429" not in str(e):
                break
            time.sleep(3 + i * 4)
    raise last


def build_feed(query, n=6, source="Google News"):
    """Google News RSS gives relevance order, not newest first — so sort by pubDate."""
    url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(query) + "&hl=ar&gl=EG&ceid=EG:ar"
    time.sleep(1.2)
    root = ET.fromstring(feed_xml(url))
    items = []
    for it in root.iter("item"):
        title = it.findtext("title") or ""
        src = it.findtext("source") or ""
        for sep in (" - ", " | "):
            if src and title.endswith(sep + src):
                title = title[: -len(sep + src)]
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) > 120:                      # some feeds put the whole article in the title
            title = title[:117].rstrip() + "…"
        dt = news_dt(it.findtext("pubDate"))
        if dt is None:                            # undated item: cannot be sorted honestly
            continue
        items.append({"title": title, "src": src, "url": it.findtext("link") or "",
                      "date": it.findtext("pubDate") or "", "_dt": dt})
    items.sort(key=lambda it: it["_dt"], reverse=True)   # newest first
    return news_meta(items[:n], source)


# ---------------- education ----------------
def build_education():
    """Education news newest first; Bakalorya items are tagged so they stay recognisable."""
    merged, seen = [], set()
    for query, tag, n in (('"البكالوريا المصرية"', "بكالوريا", 8), ('"التعليم" مصر', "", 6)):
        feed = build_feed(query, n)
        for it in feed["items"]:
            k = re.sub(r"\s+", " ", it["title"])[:48]
            if k in seen:
                continue
            seen.add(k)
            it = dict(it)
            if tag and "البكالوريا" in it["title"]:
                it["tag"] = tag
            it["_dt"] = news_dt(it.get("date"))
            merged.append(it)
    merged.sort(key=lambda it: it["_dt"] or datetime(1970, 1, 1, tzinfo=CAIRO), reverse=True)
    return news_meta(merged[:6], "Google News")


# ---------------- gold ----------------
def build_gold():
    items, updated, as_of = [], None, None
    for karat, slug in (("٢٤", "gold-24"), ("٢١", "gold-21"), ("١٨", "gold-18")):
        try:
            html_raw = fetch("https://eg-pricey.com/prices/%s/" % slug)
        except Exception:
            continue
        t = flat(html_raw)
        m = re.search(r"آخر تحديث \|([\d:]+ [صم])", t)
        if m and not updated:
            updated = m.group(1)
        if not as_of:
            end = re.search(r"إلى\s+(\d{1,2})\s+(%s)\s+(\d{4})" % "|".join(AR_MONTHS), t)
            if end:
                as_of = "%04d-%02d-%02d" % (int(end.group(3)), AR_MONTHS[end.group(2)], int(end.group(1)))
        sell = re.search(r"\|(\d[\d,]*)\|ج\.م/جرام\|تشتري بـ", t)
        buy = re.search(r"تبيع بـ\|\s*\|(\d[\d,]*)\|", t)
        if sell:
            items.append({"k": "عيار " + karat,
                          "ask": float(sell.group(1).replace(",", "")),
                          "bid": float(buy.group(1).replace(",", "")) if buy else None})
    return {"asOf": as_of, "updated": updated, "source": "iSagha والبنوك المصرية", "items": items}


# ---------------- goods ----------------
def build_goods():
    t = flat(fetch("https://eg-pricey.com/food/"))
    i = t.find("الأصل|السعر|مقارنة بالأمس|الوحدة")
    block = t[i:i + 4000] if i >= 0 else t
    rows = re.findall(r"\|([\u0600-\u06FF][^|]{1,24})\|([\d.,]+)\|(▲|▼)\|([\d.]+)%\|(?:ارتفاع|انخفاض) [\d.]+% عن الأمس\|([^|]{1,12})", block)
    items = [{"name": n.strip(), "price": float(p.replace(",", "")),
              "chg": float(c) * (1 if a == "▲" else -1), "unit": u.replace("ج.م/", "").strip()}
             for n, p, a, c, u in rows]
    if not items:
        rows2 = re.findall(r"\|([\u0600-\u06FF][^|]{1,24})\|(?:▲|▼)\|([\d.]+)%\|(?:ارتفاع|انخفاض) [\d.]+% عن الأمس\|([\d.,]+)", block)
        items = [{"name": n.strip(), "price": float(p.replace(",", "")), "chg": float(c), "unit": ""} for n, c, p in rows2]
    data_day = None
    try:
        data_day = ar_date(flat(fetch("https://eg-pricey.com/prices/rice/")).split("بيانات يوم")[-1][:60])
    except Exception:
        pass
    return {"asOf": data_day, "source": "بيانات حكومية (IDSC) عبر إيجي برايسي",
            "scope": "متوسط وطني — مش سعر شبين الكوم", "items": items[:12]}


# ---------------- registry ----------------
# Adding a section = one line here with its own fetch/parse function.
SECTIONS = [
    ("matches", build_matches),
    ("weather", build_weather),
    ("cpa", lambda: build_feed('"حماية المستهلك"', 6)),
    ("education", build_education),
    ("mn", lambda: build_feed('"المنوفية"', 6)),
    ("gold", build_gold),
    ("goods", build_goods),
]


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "data.json"
    prev = {}
    if os.path.exists(out):
        try:
            with open(out, encoding="utf-8") as f:
                prev = json.load(f).get("sections", {})
        except Exception:
            prev = {}
    data = {"generatedAt": datetime.now(CAIRO).isoformat(timespec="seconds"), "sections": {}}
    for key, fn in SECTIONS:
        try:
            sec = fn()
            if not sec.get("items"):
                raise ValueError("section returned no items")
            data["sections"][key] = sec
        except Exception as e:
            old = prev.get(key) or {}
            if old.get("items"):                 # keep the last good data, with its own old timestamps
                keep = dict(old)
                keep["carried"] = "%s: %s" % (type(e).__name__, e)
                data["sections"][key] = keep
            else:
                data["sections"][key] = {"asOf": None, "items": [], "error": "%s: %s" % (type(e).__name__, e)}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: len(v.get("items", [])) for k, v in data["sections"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
